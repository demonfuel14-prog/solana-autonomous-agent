from decimal import Decimal, ROUND_UP
from .config import Settings
from .models import Position, Side, TradeRecord
from .risk import money

class PaperBroker:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.cash = settings.starting_balance
        self.positions: dict[str, Position] = {}
        self.trades: list[TradeRecord] = []
        self.realized_pnl = Decimal("0")

    def buy(self, mint: str, symbol: str, price: Decimal, notional: Decimal, reason: str) -> TradeRecord:
        if mint in self.positions: raise ValueError("duplicate open position")
        if not price.is_finite() or price <= 0: raise ValueError("price must be finite and positive")
        if notional <= 0 or notional > self.cash: raise ValueError("invalid or unaffordable notional")
        execution = price * (Decimal("1") + self.settings.slippage_rate)
        fee = (notional * self.settings.fee_rate).quantize(Decimal("0.01"), rounding=ROUND_UP)
        qty = (notional - fee) / execution
        if qty <= 0: raise ValueError("quantity rounds to zero")
        cost = notional
        self.cash -= cost
        pos = Position(mint=mint, symbol=symbol, quantity=qty, entry_price=execution,
                       cost_basis_usd=cost, stop_price=(cost / qty) * Decimal("0.88"),
                       take_profit_price=(cost / qty) * Decimal("1.25"))
        self.positions[mint] = pos
        trade = TradeRecord(mint=mint, symbol=symbol, side=Side.BUY, quantity=qty,
                            price=execution, fee=fee, reason=reason)
        self.trades.append(trade)
        return trade

    def sell(self, mint: str, price: Decimal, reason: str) -> TradeRecord:
        if mint not in self.positions: raise ValueError("no open position")
        if not price.is_finite() or price <= 0: raise ValueError("price must be finite and positive")
        pos = self.positions.pop(mint)
        execution = price * (Decimal("1") - self.settings.slippage_rate)
        gross = pos.quantity * execution
        fee = (gross * self.settings.fee_rate).quantize(Decimal("0.01"), rounding=ROUND_UP)
        net = gross - fee
        pnl = net - pos.cost_basis_usd
        self.cash += net
        self.realized_pnl += pnl
        trade = TradeRecord(mint=mint, symbol=pos.symbol, side=Side.SELL, quantity=pos.quantity,
                            price=execution, fee=fee, reason=reason)
        self.trades.append(trade)
        return trade

    def equity(self, prices: dict[str, Decimal]) -> Decimal:
        total = self.cash
        for mint, pos in self.positions.items():
            price = prices.get(mint)
            if price is not None and price.is_finite() and price > 0:
                total += pos.quantity * price
        return total
