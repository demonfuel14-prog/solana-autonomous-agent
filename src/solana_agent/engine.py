from .config import Settings
from .journal import Journal
from .market_data import DexScreenerClient
from .paper import PaperBroker
from .risk import RiskManager
from .scoring import MarketScorer

class TradingEngine:
    def __init__(self, settings: Settings, market: DexScreenerClient, broker: PaperBroker, journal: Journal):
        self.settings, self.market, self.broker, self.journal = settings, market, broker, journal
        self.scorer = MarketScorer(settings); self.risk = RiskManager(settings)

    def scan_once(self) -> dict[str, object]:
        pairs = self.market.trending_solana_pairs()
        prices = {p.base_mint: p.price_usd for p in pairs}
        exits: list[str] = []
        exited_mints: set[str] = set()
        for mint, pos in list(self.broker.positions.items()):
            price = prices.get(mint)
            if price is None: continue
            reason = self.risk.exit_reason(pos, price)
            if reason:
                trade = self.broker.sell(mint, price, reason); self.journal.record_trade(trade)
                exits.append(mint); exited_mints.add(mint)
        candidates = []
        for pair in pairs:
            if pair.base_mint in self.broker.positions or pair.base_mint in exited_mints: continue
            signal = self.scorer.evaluate(pair); self.journal.record_decision(signal)
            if signal.action.value == "buy": candidates.append((signal.score, pair, signal))
        entries: list[str] = []
        for _, pair, signal in sorted(candidates, key=lambda item: item[0], reverse=True):
            allowed, reason, size = self.risk.can_enter(signal, pair, self.broker.cash,
                len(self.broker.positions), self.broker.realized_pnl)
            if not allowed: continue
            trade = self.broker.buy(pair.base_mint, pair.base_symbol, pair.price_usd, size, reason)
            self.journal.record_trade(trade); entries.append(pair.base_mint)
        return {"markets_seen": len(pairs), "entries": entries, "exits": exits,
                "cash": str(self.broker.cash), "open_positions": len(self.broker.positions),
                "realized_pnl": str(self.broker.realized_pnl), "equity": str(self.broker.equity(prices))}
