from decimal import Decimal, ROUND_DOWN

from .config import Settings
from .models import MarketPair, Position, Signal

CENT = Decimal("0.01")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_DOWN)


class RiskManager:
    def __init__(self, settings: Settings):
        self.settings = settings

    def entry_size(
        self,
        cash: Decimal,
        open_positions: int,
        daily_realized_pnl: Decimal,
    ) -> Decimal:
        daily_loss_limit = self.settings.starting_balance * self.settings.max_daily_loss_pct
        if daily_realized_pnl <= -daily_loss_limit:
            return Decimal("0")
        if open_positions >= self.settings.max_open_positions or cash <= 0:
            return Decimal("0")
        cap = self.settings.starting_balance * self.settings.max_position_pct
        return money(min(cash, cap))

    def can_enter(
        self,
        signal: Signal,
        pair: MarketPair,
        cash: Decimal,
        open_positions: int,
        daily_realized_pnl: Decimal,
    ) -> tuple[bool, str, Decimal]:
        zero = Decimal("0")
        if signal.action.value != "buy":
            return False, "signal does not authorize entry", zero
        if not pair.price_usd.is_finite() or pair.price_usd <= 0:
            return False, "invalid market price", zero
        if not pair.liquidity_usd.is_finite() or pair.liquidity_usd <= 0:
            return False, "invalid market liquidity", zero
        size = self.entry_size(cash, open_positions, daily_realized_pnl)
        if size <= 0:
            return False, "risk limit, daily loss limit, or cash limit", zero
        liquidity_cap = pair.liquidity_usd * Decimal("0.005")
        if size > liquidity_cap:
            size = money(liquidity_cap)
        if size <= 0:
            return False, "position size below minimum", zero
        return True, "risk checks passed", size

    @staticmethod
    def exit_reason(position: Position, current_price: Decimal) -> str | None:
        if not current_price.is_finite() or current_price <= 0:
            return "invalid price; fail closed"
        if current_price <= position.stop_price:
            return "stop loss triggered"
        if current_price >= position.take_profit_price:
            return "take profit triggered"
        return None
