from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from .models import MarketPair
from .resilience import ResilientHttp


class MarketDataUnavailable(RuntimeError):
    pass


class DexScreenerClient:
    BASE = "https://api.dexscreener.com"
    DISCOVERY_PATHS = (
        "/token-profiles/latest/v1",
        "/token-profiles/recent-updates/v1",
        "/token-boosts/latest/v1",
        "/token-boosts/top/v1",
        "/community-takeovers/latest/v1",
    )
    SEARCH_TERMS = ("SOL", "USDC", "USDT")

    def __init__(self, timeout: float = 12.0, client: httpx.Client | None = None,
                 max_workers: int = 4, max_tokens: int = 500) -> None:
        self.client = client or httpx.Client(timeout=timeout, headers={
            "User-Agent": "solana-autonomous-agent/0.2",
            "Accept": "application/json",
        })
        self._owns_client = client is None
        if not 1 <= max_workers <= 8 or not 1 <= max_tokens <= 500:
            raise ValueError("max_workers must be 1..8 and max_tokens 1..500")
        self.max_workers = max_workers
        self.max_tokens = max_tokens
        self.http = ResilientHttp(self.client, max_attempts=3)

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    @staticmethod
    def _dec(value: object, default: str = "0") -> Decimal:
        try:
            result = Decimal(str(value))
            return result if result.is_finite() else Decimal(default)
        except (InvalidOperation, ValueError, TypeError):
            return Decimal(default)

    @staticmethod
    def _addresses(payload: Any) -> list[str]:
        if not isinstance(payload, list):
            return []
        result: list[str] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            if str(item.get("chainId", "")).lower() != "solana":
                continue
            address = str(item.get("tokenAddress", "")).strip()
            if address and address not in result:
                result.append(address)
        return result

    def _fetch_token_batch(self, addresses: list[str]) -> list[Any]:
        joined = ",".join(addresses)
        payload = self.http.get_json(f"{self.BASE}/tokens/v1/solana/{joined}")
        return payload if isinstance(payload, list) else []

    def trending_solana_pairs(self, limit: int = 100) -> list[MarketPair]:
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")

        # Fail loudly on a malformed primary feed; secondary feeds remain independent.
        primary = self.http.get_json(f"{self.BASE}{self.DISCOVERY_PATHS[0]}")
        if not isinstance(primary, list):
            raise ValueError("unexpected token profile response")
        feeds: list[Any] = [primary]
        successful_feeds = 1
        first_error: Exception | None = None
        for path in self.DISCOVERY_PATHS[1:]:
            try:
                payload = self.http.get_json(f"{self.BASE}{path}")
                successful_feeds += 1
                feeds.append(payload)
            except Exception as exc:
                if first_error is None:
                    first_error = exc
                feeds.append([])

        addresses: list[str] = []
        for feed in feeds:
            for address in self._addresses(feed):
                if address not in addresses:
                    addresses.append(address)
                if len(addresses) >= self.max_tokens:
                    break
            if len(addresses) >= self.max_tokens:
                break

        # Pair search is complementary to token-profile discovery; all results are
        # still chain-filtered before normalization.
        direct_pairs: list[Any] = []
        for term in self.SEARCH_TERMS:
            try:
                search_payload = self.http.get_json(
                    f"{self.BASE}/latest/dex/search", params={"q": term}
                )
                if isinstance(search_payload, dict) and isinstance(search_payload.get("pairs"), list):
                    direct_pairs.extend(search_payload["pairs"])
            except Exception as exc:
                if first_error is None:
                    first_error = exc

        if successful_feeds == 0 and not direct_pairs:
            raise MarketDataUnavailable("all DexScreener discovery feeds failed") from first_error
        if not addresses and not direct_pairs:
            return []

        batches = [addresses[i:i + 30] for i in range(0, len(addresses), 30)]
        raw_pairs: list[Any] = list(direct_pairs)
        batch_errors = 0
        if batches:
            with ThreadPoolExecutor(max_workers=min(self.max_workers, len(batches))) as pool:
                futures = [pool.submit(self._fetch_token_batch, batch) for batch in batches]
                for future in as_completed(futures):
                    try:
                        raw_pairs.extend(future.result())
                    except Exception:
                        batch_errors += 1
        if not raw_pairs and batches and batch_errors == len(batches) and not direct_pairs:
            raise MarketDataUnavailable("all pair-detail batches failed") from first_error

        received_at = datetime.now(timezone.utc)
        pairs: list[MarketPair] = []
        for raw in raw_pairs:
            if not isinstance(raw, dict) or str(raw.get("chainId", "")).lower() != "solana":
                continue
            base = raw.get("baseToken") or {}
            quote = raw.get("quoteToken") or {}
            tx = raw.get("txns") or {}
            vol = raw.get("volume") or {}
            liq = raw.get("liquidity") or {}
            change = raw.get("priceChange") or {}
            m5 = tx.get("m5") or {}
            if not all(isinstance(value, dict) for value in (base, quote, tx, vol, liq, change, m5)):
                continue
            created = raw.get("pairCreatedAt")
            try:
                created_at = datetime.fromtimestamp(float(created) / 1000, tz=timezone.utc) if created else None
            except (ValueError, TypeError, OverflowError, OSError):
                created_at = None
            try:
                pair = MarketPair(
                    chain_id="solana",
                    pair_address=str(raw.get("pairAddress", "")),
                    base_mint=str(base.get("address", "")),
                    base_symbol=str(base.get("symbol", "UNKNOWN")),
                    quote_symbol=str(quote.get("symbol", "UNKNOWN")),
                    price_usd=self._dec(raw.get("priceUsd")),
                    liquidity_usd=self._dec(liq.get("usd")),
                    volume_5m_usd=self._dec(vol.get("m5")),
                    volume_1h_usd=self._dec(vol.get("h1")),
                    volume_24h_usd=self._dec(vol.get("h24")),
                    buys_5m=int(m5.get("buys", 0) or 0),
                    sells_5m=int(m5.get("sells", 0) or 0),
                    price_change_5m_pct=self._dec(change.get("m5")),
                    price_change_1h_pct=self._dec(change.get("h1")),
                    market_cap_usd=self._dec(raw.get("marketCap")),
                    fdv_usd=self._dec(raw.get("fdv")),
                    pair_created_at=created_at,
                    observed_at=received_at,
                    data_source="dexscreener",
                )
                if pair.pair_address and pair.base_mint and pair.price_usd > 0:
                    pairs.append(pair)
            except (ValueError, TypeError):
                continue

        # Preserve pair-level market data, but select the deepest pool per mint
        # because the current broker maintains at most one position per mint.
        best: dict[str, MarketPair] = {}
        for pair in pairs:
            old = best.get(pair.base_mint)
            if old is None or pair.liquidity_usd > old.liquidity_usd:
                best[pair.base_mint] = pair
        return sorted(best.values(), key=lambda pair: pair.liquidity_usd, reverse=True)[:limit]
