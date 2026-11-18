from __future__ import annotations
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import httpx
from .models import MarketPair

class DexScreenerClient:
    BASE = "https://api.dexscreener.com"
    def __init__(self, timeout: float = 12.0, client: httpx.Client | None = None):
        self.client = client or httpx.Client(timeout=timeout, headers={"User-Agent": "solana-autonomous-agent/0.1"})
        self._owns_client = client is None

    def close(self) -> None:
        if self._owns_client: self.client.close()

    @staticmethod
    def _dec(value: object, default: str = "0") -> Decimal:
        try:
            result = Decimal(str(value))
            return result if result.is_finite() else Decimal(default)
        except (InvalidOperation, ValueError, TypeError): return Decimal(default)

    def trending_solana_pairs(self, limit: int = 100) -> list[MarketPair]:
        if not 1 <= limit <= 500: raise ValueError("limit must be between 1 and 500")
        response = self.client.get(f"{self.BASE}/token-profiles/latest/v1")
        response.raise_for_status()
        profiles = response.json()
        if not isinstance(profiles, list): raise ValueError("unexpected token profile response")
        seen: set[str] = set(); pairs: list[MarketPair] = []
        for item in profiles:
            if not isinstance(item, dict) or str(item.get("chainId", "")).lower() != "solana": continue
            address = str(item.get("tokenAddress", "")).strip()
            if not address or address in seen: continue
            seen.add(address)
            try:
                detail = self.client.get(f"{self.BASE}/token-pairs/v1/solana/{address}")
                detail.raise_for_status(); payload = detail.json()
            except (httpx.HTTPError, ValueError): continue
            if not isinstance(payload, list): continue
            for raw in payload:
                if not isinstance(raw, dict): continue
                base = raw.get("baseToken") or {}; tx = raw.get("txns") or {}; vol = raw.get("volume") or {}
                liq = raw.get("liquidity") or {}; change = raw.get("priceChange") or {}; m5 = tx.get("m5") or {}
                created = raw.get("pairCreatedAt")
                try: created_at = datetime.fromtimestamp(float(created) / 1000, tz=timezone.utc) if created else None
                except (ValueError, TypeError, OverflowError): created_at = None
                try:
                    pairs.append(MarketPair(chain_id="solana", pair_address=str(raw.get("pairAddress", "")),
                        base_mint=str(base.get("address", address)), base_symbol=str(base.get("symbol", "UNKNOWN")),
                        price_usd=self._dec(raw.get("priceUsd")), liquidity_usd=self._dec(liq.get("usd")),
                        volume_5m_usd=self._dec(vol.get("m5")), volume_1h_usd=self._dec(vol.get("h1")),
                        volume_24h_usd=self._dec(vol.get("h24")), buys_5m=int(m5.get("buys", 0) or 0),
                        sells_5m=int(m5.get("sells", 0) or 0), price_change_5m_pct=self._dec(change.get("m5")),
                        price_change_1h_pct=self._dec(change.get("h1")), market_cap_usd=self._dec(raw.get("marketCap")),
                        fdv_usd=self._dec(raw.get("fdv")), pair_created_at=created_at))
                except (ValueError, TypeError): continue
            if len(pairs) >= limit: break
        best: dict[str, MarketPair] = {}
        for pair in pairs:
            old = best.get(pair.base_mint)
            if old is None or pair.liquidity_usd > old.liquidity_usd: best[pair.base_mint] = pair
        return sorted(best.values(), key=lambda p: p.liquidity_usd, reverse=True)[:limit]
