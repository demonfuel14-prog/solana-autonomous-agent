from __future__ import annotations
from datetime import datetime, timezone
from decimal import Decimal, ROUND_UP
from typing import Any
from pydantic import ValidationError
from .config import Settings
from .models import Position, Side, TradeRecord

class PaperBroker:
    """Paper broker whose complete account state can be checkpointed and restored."""
    def __init__(self, settings: Settings):
        self.settings = settings
        self.cash = settings.starting_balance
        self.positions: dict[str, Position] = {}
        self.trades: list[TradeRecord] = []
        self.realized_pnl = Decimal("0")
        self.daily_realized_pnl = Decimal("0")
        self.daily_pnl_date = datetime.now(timezone.utc).date().isoformat()

    def _roll_daily_pnl(self) -> None:
        today = datetime.now(timezone.utc).date().isoformat()
        if self.daily_pnl_date != today:
            self.daily_realized_pnl = Decimal("0")
            self.daily_pnl_date = today

    def export_state(self) -> dict[str, Any]:
        self._roll_daily_pnl()
        return {
            "starting_balance": str(self.settings.starting_balance),
            "cash": str(self.cash), "realized_pnl": str(self.realized_pnl),
            "daily_realized_pnl": str(self.daily_realized_pnl),
            "daily_pnl_date": self.daily_pnl_date,
            "positions": [position.model_dump(mode="json") for position in self.positions.values()],
        }

    def restore_state(self, state: dict[str, Any]) -> None:
        try:
            cash = Decimal(str(state["cash"]))
            realized = Decimal(str(state["realized_pnl"]))
            daily = Decimal(str(state.get("daily_realized_pnl", "0")))
            daily_date = str(state.get("daily_pnl_date", ""))
            raw_positions = state["positions"]
            if not isinstance(raw_positions, list):
                raise ValueError("positions must be a list")
            positions = [Position.model_validate(item) for item in raw_positions]
        except (KeyError, TypeError, ValueError, ValidationError) as exc:
            raise RuntimeError("persisted broker state failed validation; refusing to reset") from exc
        if not cash.is_finite() or cash < 0 or not realized.is_finite() or not daily.is_finite():
            raise RuntimeError("persisted broker balances are invalid; refusing to reset")
        if len({position.mint for position in positions}) != len(positions):
            raise RuntimeError("persisted broker contains duplicate positions")
        if len(positions) > self.settings.max_open_positions:
            raise RuntimeError("persisted positions exceed the configured risk cap")
        basis = sum((position.cost_basis_usd for position in positions), Decimal("0"))
        if abs((cash + basis) - (self.settings.starting_balance + realized)) > Decimal("0.02"):
            raise RuntimeError("persisted ledger does not reconcile; refusing to reset")
        self.cash, self.realized_pnl = cash, realized
        self.daily_realized_pnl = daily
        self.daily_pnl_date = daily_date or datetime.now(timezone.utc).date().isoformat()
        self.positions = {position.mint: position for position in positions}
        self._roll_daily_pnl()
        self.trades = []

    def buy(self, mint: str, symbol: str, price: Decimal, notional: Decimal, reason: str,
            extra_slippage_rate: Decimal = Decimal("0")) -> TradeRecord:
        if mint in self.positions:
            raise ValueError("duplicate open position")
        if not price.is_finite() or price <= 0:
            raise ValueError("price must be finite and positive")
        if not extra_slippage_rate.is_finite() or not 0 <= extra_slippage_rate < Decimal("0.1"):
            raise ValueError("extra slippage must be finite and in [0, 0.1)")
        if not notional.is_finite() or notional <= 0 or notional > self.cash:
            raise ValueError("invalid or unaffordable notional")
        total_slippage = self.settings.slippage_rate + extra_slippage_rate
        if total_slippage >= Decimal("0.1"):
            raise ValueError("combined slippage exceeds safe simulation limit")
        execution = price * (Decimal("1") + total_slippage)
        fee = (notional * self.settings.fee_rate).quantize(Decimal("0.01"), rounding=ROUND_UP)
        qty = (notional - fee) / execution
        if qty <= 0:
            raise ValueError("quantity rounds to zero")
        self.cash -= notional
        position = Position(
            mint=mint, symbol=symbol, quantity=qty, entry_price=execution,
            cost_basis_usd=notional, stop_price=(notional / qty) * Decimal("0.88"),
            take_profit_price=(notional / qty) * Decimal("1.25"),
        )
        self.positions[mint] = position
        trade = TradeRecord(mint=mint, symbol=symbol, side=Side.BUY, quantity=qty,
                            price=execution, fee=fee, reason=reason)
        self.trades.append(trade)
        return trade

    def sell(self, mint: str, price: Decimal, reason: str) -> TradeRecord:
        if mint not in self.positions:
            raise ValueError("no open position")
        if not price.is_finite() or price <= 0:
            raise ValueError("price must be finite and positive")
        position = self.positions[mint]
        execution = price * (Decimal("1") - self.settings.slippage_rate)
        gross = position.quantity * execution
        fee = (gross * self.settings.fee_rate).quantize(Decimal("0.01"), rounding=ROUND_UP)
        net = gross - fee
        pnl = net - position.cost_basis_usd
        if net < 0:
            raise RuntimeError("simulated sell proceeds cannot be negative")
        self.cash += net
        self.realized_pnl += pnl
        self._roll_daily_pnl()
        self.daily_realized_pnl += pnl
        del self.positions[mint]
        trade = TradeRecord(mint=mint, symbol=position.symbol, side=Side.SELL,
                            quantity=position.quantity, price=execution, fee=fee, reason=reason)
        self.trades.append(trade)
        return trade

    def equity(self, prices: dict[str, Decimal]) -> Decimal:
        total = self.cash
        for mint, position in self.positions.items():
            price = prices.get(mint)
            if price is not None and price.is_finite() and price > 0:
                total += position.quantity * price
        return total
