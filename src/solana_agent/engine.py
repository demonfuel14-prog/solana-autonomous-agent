from __future__ import annotations
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from .config import Settings
from .journal import Journal
from .market_data import DexScreenerClient
from .models import MarketPair, TradeRecord
from .paper import PaperBroker
from .quotes import GeckoTerminalVerifier, JupiterQuoteClient, QuoteUnavailable, prices_agree
from .risk import RiskManager
from .scoring import MarketScorer

class TradingEngine:
    def __init__(self, settings: Settings, market: DexScreenerClient, broker: PaperBroker,
                 journal: Journal, quote_client: JupiterQuoteClient | None = None,
                 verifier: GeckoTerminalVerifier | None = None):
        self.settings, self.market, self.broker, self.journal = settings, market, broker, journal
        self.quote_client, self.verifier = quote_client, verifier
        self.scorer = MarketScorer(settings)
        self.risk = RiskManager(settings)
        persisted = self.journal.load_account_state()
        if persisted is None:
            self.journal.save_account_state(self.broker.export_state())
        else:
            self.broker.restore_state(persisted)
            # Upgrade older checkpoints with current account metadata on startup.
            self.journal.save_account_state(self.broker.export_state())

    def _fresh_price(self, pair: MarketPair, now: datetime) -> bool:
        age = (now - pair.observed_at).total_seconds()
        return -5 <= age <= self.settings.max_market_data_age_seconds

    def _commit_trade(self, trade: TradeRecord, fresh_prices: dict[str, Decimal],
                      all_positions_fresh: bool, marked_at: datetime) -> None:
        state = self.broker.export_state()
        if all_positions_fresh:
            state["equity"] = str(self.broker.equity(fresh_prices))
            state["equity_marked_at"] = marked_at.isoformat()
        else:
            state["equity"] = None
            state["equity_marked_at"] = None
        try:
            self.journal.record_trade_and_state(trade, state)
        except Exception:
            committed = self.journal.load_account_state()
            if committed is not None:
                self.broker.restore_state(committed)
            raise

    def scan_once(self) -> dict[str, object]:
        pairs = self.market.trending_solana_pairs(limit=self.settings.max_discovery_tokens)
        self.journal.record_observations(pairs)
        now = datetime.now(timezone.utc)
        fresh_pairs = [pair for pair in pairs if self._fresh_price(pair, now)]
        prices = {pair.base_mint: pair.price_usd for pair in fresh_pairs}
        exits: list[str] = []
        stale_positions: list[str] = []
        exited_mints: set[str] = set()

        for mint, position in list(self.broker.positions.items()):
            price = prices.get(mint)
            if price is None:
                stale_positions.append(mint)
                continue
            reason = self.risk.exit_reason(position, price)
            if reason:
                trade = self.broker.sell(mint, price, reason)
                all_fresh = all(other_mint in prices for other_mint in self.broker.positions)
                self._commit_trade(trade, prices, all_fresh, now)
                exits.append(mint)
                exited_mints.add(mint)

        candidates: list[tuple[int, MarketPair, Any]] = []
        for pair in fresh_pairs:
            if pair.base_mint in self.broker.positions or pair.base_mint in exited_mints:
                continue
            signal = self.scorer.evaluate(pair)
            self.journal.record_decision(signal)
            if signal.action.value == "buy":
                candidates.append((signal.score, pair, signal))

        entries: list[str] = []
        rejected_quotes: list[dict[str, str]] = []
        independent_check_used = False
        for _, pair, signal in sorted(candidates, key=lambda item: item[0], reverse=True):
            allowed, reason, size = self.risk.can_enter(
                signal, pair, self.broker.cash, len(self.broker.positions),
                self.broker.daily_realized_pnl)
            if not allowed:
                continue

            extra_slippage = Decimal("0")
            quote_reason = "offline synthetic fill model"
            if self.settings.require_jupiter_quote:
                if self.quote_client is None:
                    rejected_quotes.append({"mint": pair.base_mint, "reason": "Jupiter quote client unavailable"})
                    continue
                try:
                    quote = self.quote_client.preview_buy(
                        pair.base_mint, size, self.settings.max_price_impact_pct)
                    self.journal.record_quote(pair.base_mint, quote)
                except (QuoteUnavailable, ValueError) as exc:
                    rejected_quotes.append({"mint": pair.base_mint, "reason": str(exc)})
                    continue
                extra_slippage = quote.price_impact_pct / Decimal("100")
                quote_reason = (f"Jupiter quote-only route; price impact {quote.price_impact_pct}%; "
                                f"routes {','.join(quote.route_labels) or 'provider route'}")

            if self.settings.enable_gecko_verification:
                if independent_check_used:
                    rejected_quotes.append({"mint": pair.base_mint,
                                            "reason": "one secondary verification budget per scan"})
                    continue
                independent_check_used = True
                if self.verifier is None:
                    rejected_quotes.append({"mint": pair.base_mint,
                                            "reason": "independent verifier unavailable"})
                    continue
                try:
                    secondary = self.verifier.price_usd(pair.base_mint)
                except Exception as exc:
                    rejected_quotes.append({"mint": pair.base_mint,
                                            "reason": f"secondary price unavailable: {type(exc).__name__}"})
                    continue
                if not prices_agree(pair.price_usd, secondary,
                                    self.settings.max_secondary_price_deviation_pct):
                    rejected_quotes.append({"mint": pair.base_mint,
                                            "reason": "independent prices disagree"})
                    continue

            trade = self.broker.buy(
                pair.base_mint, pair.base_symbol, pair.price_usd, size,
                f"{reason}; {quote_reason}", extra_slippage_rate=extra_slippage)
            self._commit_trade(trade, prices,
                               all(mint in prices for mint in self.broker.positions), now)
            entries.append(pair.base_mint)
            # The free quote API is rate limited; at most one fill per scan.
            break

        all_positions_fresh = all(mint in prices for mint in self.broker.positions)
        state = self.broker.export_state()
        state["equity"] = str(self.broker.equity(prices)) if all_positions_fresh else None
        state["equity_marked_at"] = now.isoformat() if all_positions_fresh else None
        self.journal.save_account_state(state)
        self.journal.record_account_snapshot(state)
        equity = self.broker.equity(prices) if all_positions_fresh else None
        provider_health: dict[str, dict[str, Any]] = {}
        for name, provider in (
            ("dexscreener", self.market),
            ("jupiter", self.quote_client),
            ("geckoterminal", self.verifier),
        ):
            transport = getattr(provider, "http", None)
            snapshot = getattr(transport, "stats_snapshot", None)
            if callable(snapshot):
                provider_health[name] = snapshot()
        if provider_health:
            self.journal.record_provider_health(provider_health)
        return {
            "mode": "paper", "markets_seen": len(pairs), "fresh_markets": len(fresh_pairs),
            "stale_markets": len(pairs) - len(fresh_pairs), "entries": entries, "exits": exits,
            "stale_positions": stale_positions, "rejected_quotes": rejected_quotes,
            "cash": str(self.broker.cash), "open_positions": len(self.broker.positions),
            "realized_pnl": str(self.broker.realized_pnl),
            "daily_realized_pnl": str(self.broker.daily_realized_pnl),
            "equity": str(equity) if equity is not None else None,
            "equity_status": "fresh" if all_positions_fresh else "stale_or_unavailable",
            "provider_health": provider_health,
        }
