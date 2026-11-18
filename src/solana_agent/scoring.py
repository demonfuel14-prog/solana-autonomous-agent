from decimal import Decimal

from .config import Settings
from .models import DecisionAction, MarketPair, Signal


class MarketScorer:
    """Transparent deterministic baseline scorer; no opaque LLM makes trade decisions."""

    def __init__(self, settings: Settings):
        self.settings = settings

    def evaluate(self, pair: MarketPair) -> Signal:
        reasons: list[str] = []
        warnings: list[str] = []
        hard_reject: list[str] = []

        if pair.chain_id.lower() != "solana":
            hard_reject.append("not a Solana market")
        if not pair.base_mint or not pair.pair_address:
            hard_reject.append("missing token or pair identity")
        if pair.price_usd <= 0:
            hard_reject.append("non-positive price")
        if pair.liquidity_usd < self.settings.min_liquidity_usd:
            hard_reject.append("liquidity below minimum")
        if pair.volume_24h_usd < self.settings.min_volume_24h_usd:
            hard_reject.append("24h volume below minimum")

        age = pair.age_minutes
        if age is None:
            warnings.append("pair age unavailable or timestamp invalid")
        elif age < self.settings.min_pair_age_minutes:
            hard_reject.append("pair too new for baseline strategy")

        if pair.sells_5m > pair.buys_5m * 2 and pair.sells_5m >= 10:
            hard_reject.append("extreme short-term sell pressure")

        if hard_reject:
            return Signal(
                mint=pair.base_mint or "unknown",
                symbol=pair.base_symbol,
                score=0,
                action=DecisionAction.AVOID,
                reasons=tuple(hard_reject),
                warnings=tuple(warnings),
            )

        score = 0
        if pair.liquidity_usd >= 250_000:
            score += 25
            reasons.append("deep liquidity")
        elif pair.liquidity_usd >= 100_000:
            score += 20
            reasons.append("strong liquidity")
        elif pair.liquidity_usd >= 50_000:
            score += 15
            reasons.append("adequate liquidity")
        else:
            score += 8
            warnings.append("thin liquidity buffer")

        if pair.volume_24h_usd >= 1_000_000:
            score += 25
            reasons.append("high 24h activity")
        elif pair.volume_24h_usd >= 250_000:
            score += 20
            reasons.append("healthy 24h activity")
        elif pair.volume_24h_usd >= 100_000:
            score += 15
            reasons.append("moderate 24h activity")
        else:
            score += 8
            warnings.append("low 24h activity")

        m5 = pair.price_change_5m_pct
        h1 = pair.price_change_1h_pct
        if Decimal("1") <= m5 <= Decimal("12") and Decimal("2") <= h1 <= Decimal("35"):
            score += 25
            reasons.append("positive but not extreme momentum")
        elif Decimal("0") < m5 <= Decimal("20") and Decimal("0") < h1 <= Decimal("50"):
            score += 16
            reasons.append("positive momentum")
        elif m5 < Decimal("-8") or h1 < Decimal("-20"):
            warnings.append("negative momentum")
        else:
            score += 8
            warnings.append("momentum not confirmed")

        total = pair.buys_5m + pair.sells_5m
        ratio = Decimal(pair.buys_5m) / Decimal(total) if total else Decimal("0")
        if total >= 20 and ratio >= Decimal("0.65"):
            score += 15
            reasons.append("buy-dominant short-term flow")
        elif total >= 10 and ratio >= Decimal("0.55"):
            score += 10
            reasons.append("mild buy-side advantage")
        else:
            score += 3
            warnings.append("weak or unconfirmed buy flow")

        if age is not None and Decimal("60") <= age <= Decimal("10080"):
            score += 10
            reasons.append("established enough for baseline strategy")
        elif age is not None and age > Decimal("10080"):
            score += 5
            warnings.append("older pair; momentum may be mature")
        else:
            score += 3

        score = min(100, score)
        action = (
            DecisionAction.BUY
            if score >= self.settings.minimum_score
            else DecisionAction.AVOID
        )
        return Signal(
            mint=pair.base_mint,
            symbol=pair.base_symbol,
            score=score,
            action=action,
            reasons=tuple(reasons),
            warnings=tuple(warnings),
        )
