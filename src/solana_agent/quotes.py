from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from .resilience import ResilientHttp


USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"


class QuoteUnavailable(RuntimeError):
    pass


class QuotePreview:
    def __init__(self, input_mint: str, output_mint: str, input_amount: int,
                 output_amount: int, price_impact_pct: Decimal, route_labels: tuple[str, ...],
                 received_at: datetime, provider: str = "jupiter-swap-v2") -> None:
        self.input_mint = input_mint
        self.output_mint = output_mint
        self.input_amount = input_amount
        self.output_amount = output_amount
        self.price_impact_pct = price_impact_pct
        self.route_labels = route_labels
        self.received_at = received_at
        self.provider = provider


class JupiterQuoteClient:
    """Read-only Jupiter quote adapter. It never requests or submits a transaction."""

    BASE = "https://api.jup.ag/swap/v2/order"

    def __init__(self, api_key: str | None = None, client: httpx.Client | None = None,
                 timeout: float = 12.0, sleeper=time.sleep, clock=time.monotonic) -> None:
        headers = {"Accept": "application/json", "User-Agent": "solana-autonomous-agent/0.2"}
        if api_key:
            headers["x-api-key"] = api_key
        self.client = client or httpx.Client(timeout=timeout, headers=headers)
        self._owns_client = client is None
        self.http = ResilientHttp(self.client, max_attempts=2, base_backoff_seconds=0.5,
                                  max_backoff_seconds=2.0)
        self._minimum_interval = 0.2 if api_key else 2.0
        self._sleeper = sleeper
        self._clock = clock
        self._last_request = 0.0
        self._pace_lock = threading.Lock()

    def _pace(self) -> None:
        with self._pace_lock:
            now = self._clock()
            delay = self._minimum_interval - (now - self._last_request)
            if delay > 0:
                self._sleeper(delay)
            self._last_request = self._clock()

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def preview_buy(self, output_mint: str, amount_usd: Decimal,
                    max_price_impact_pct: Decimal = Decimal("3")) -> QuotePreview:
        if not output_mint or output_mint == USDC_MINT:
            raise ValueError("output mint must be a non-USDC token mint")
        if not amount_usd.is_finite() or amount_usd <= 0:
            raise ValueError("quote notional must be finite and positive")
        amount = int((amount_usd * Decimal("1000000")).to_integral_value())
        if amount <= 0:
            raise ValueError("quote notional is below one USDC micro-unit")
        try:
            self._pace()
            payload = self.http.get_json(self.BASE, params={
                "inputMint": USDC_MINT,
                "outputMint": output_mint,
                "amount": str(amount),
            })
        except Exception as exc:
            raise QuoteUnavailable("Jupiter quote request failed") from exc
        if (
            not isinstance(payload, dict)
            or "transaction" not in payload
            or payload["transaction"] is not None
        ):
            raise QuoteUnavailable("unexpected quote-only response")
        try:
            in_amount = int(payload["inAmount"])
            out_amount = int(payload["outAmount"])
            if "priceImpact" in payload:
                raw_impact = payload["priceImpact"]
                if isinstance(raw_impact, dict):
                    impact = Decimal(str(raw_impact["percent"]))
                else:
                    # Swap V2 priceImpact is expressed in percentage points.
                    impact = Decimal(str(raw_impact))
            elif "priceImpactPct" in payload:
                # Backwards-compatible field is a decimal ratio, unlike V2 priceImpact.
                impact = Decimal(str(payload["priceImpactPct"])) * Decimal("100")
            else:
                raise ValueError("quote did not include price impact")
        except (KeyError, ValueError, TypeError, InvalidOperation) as exc:
            raise QuoteUnavailable("Jupiter returned an incomplete or invalid quote") from exc
        if in_amount != amount:
            raise QuoteUnavailable("Jupiter input amount does not match the requested notional")
        if out_amount <= 0 or not impact.is_finite() or impact < 0:
            raise QuoteUnavailable("Jupiter quote failed numeric validation")
        if not max_price_impact_pct.is_finite() or impact > max_price_impact_pct:
            raise QuoteUnavailable(f"price impact {impact}% exceeds configured limit")
        labels: list[str] = []
        route_plan = payload.get("routePlan", [])
        if isinstance(route_plan, list):
            for route in route_plan:
                if isinstance(route, dict):
                    info = route.get("swapInfo") or {}
                    if isinstance(info, dict) and info.get("label"):
                        labels.append(str(info["label"]))
                    elif route.get("router"):
                        labels.append(str(route["router"]))
        return QuotePreview(USDC_MINT, output_mint, in_amount, out_amount,
                            impact, tuple(labels), datetime.now(timezone.utc))


class GeckoTerminalVerifier:
    """Independent read-only price cross-check, paced below the public API limit."""

    BASE = "https://api.geckoterminal.com/api/v2"

    def __init__(self, client: httpx.Client | None = None, timeout: float = 12.0,
                 sleeper=time.sleep, clock=time.monotonic) -> None:
        self.client = client or httpx.Client(timeout=timeout, headers={
            "Accept": "application/json;version=20230302",
            "User-Agent": "solana-autonomous-agent/0.2",
        })
        self._owns_client = client is None
        self.http = ResilientHttp(self.client, max_attempts=2, base_backoff_seconds=1.0,
                                  max_backoff_seconds=3.0)
        self._sleeper = sleeper
        self._clock = clock
        self._last_request = 0.0
        self._lock = threading.Lock()

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def price_usd(self, mint: str) -> Decimal:
        with self._lock:
            delay = 6.0 - (self._clock() - self._last_request)
            if delay > 0:
                self._sleeper(delay)
            self._last_request = self._clock()
        payload: Any = self.http.get_json(
            f"{self.BASE}/networks/solana/tokens/{mint}/pools",
            params={"page": "1"},
            headers={"Accept": "application/json;version=20230302"},
        )
        data = payload.get("data", []) if isinstance(payload, dict) else []
        if not isinstance(data, list):
            raise QuoteUnavailable("GeckoTerminal returned an invalid pool list")
        prices: list[tuple[Decimal, Decimal]] = []
        for pool in data:
            if not isinstance(pool, dict):
                continue
            attrs = pool.get("attributes") or {}
            rel = pool.get("relationships") or {}
            base = ((rel.get("base_token") or {}).get("data") or {}).get("id", "")
            quote = ((rel.get("quote_token") or {}).get("data") or {}).get("id", "")
            field = "base_token_price_usd" if str(base).endswith(mint) else (
                "quote_token_price_usd" if str(quote).endswith(mint) else None
            )
            if field is None:
                continue
            try:
                price = Decimal(str(attrs[field]))
                liquidity = Decimal(str(attrs.get("reserve_in_usd") or "0"))
            except (KeyError, InvalidOperation, ValueError, TypeError):
                continue
            if price.is_finite() and price > 0 and liquidity.is_finite() and liquidity >= 0:
                prices.append((liquidity, price))
        if not prices:
            raise QuoteUnavailable("GeckoTerminal has no usable pool price for mint")
        prices.sort(key=lambda item: item[0], reverse=True)
        return prices[0][1]


def prices_agree(primary: Decimal, secondary: Decimal, max_deviation_pct: Decimal) -> bool:
    if not all(value.is_finite() and value > 0 for value in (primary, secondary)):
        return False
    if not max_deviation_pct.is_finite() or max_deviation_pct < 0:
        return False
    deviation = abs(primary - secondary) / primary * Decimal("100")
    return deviation <= max_deviation_pct
