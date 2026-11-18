from __future__ import annotations
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

D0 = Decimal("0")

class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"

class DecisionAction(StrEnum):
    BUY = "buy"
    HOLD = "hold"
    SELL = "sell"
    AVOID = "avoid"

class MarketPair(BaseModel):
    model_config = ConfigDict(frozen=True)
    chain_id: str
    pair_address: str
    base_mint: str
    base_symbol: str = "UNKNOWN"
    quote_symbol: str = "USD"
    price_usd: Decimal
    liquidity_usd: Decimal = D0
    volume_5m_usd: Decimal = D0
    volume_1h_usd: Decimal = D0
    volume_24h_usd: Decimal = D0
    buys_5m: int = 0
    sells_5m: int = 0
    price_change_5m_pct: Decimal = D0
    price_change_1h_pct: Decimal = D0
    market_cap_usd: Decimal = D0
    fdv_usd: Decimal = D0
    pair_created_at: datetime | None = None
    observed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source_observed_at: datetime | None = None
    data_source: str = "unknown"

    @field_validator("price_usd", "liquidity_usd", "volume_5m_usd", "volume_1h_usd",
                     "volume_24h_usd", "market_cap_usd", "fdv_usd")
    @classmethod
    def non_negative_money(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value < 0:
            raise ValueError("monetary market fields must be finite and non-negative")
        return value

    @field_validator("price_change_5m_pct", "price_change_1h_pct")
    @classmethod
    def finite_change(cls, value: Decimal) -> Decimal:
        if not value.is_finite():
            raise ValueError("price changes must be finite")
        return value

    @field_validator("buys_5m", "sells_5m")
    @classmethod
    def non_negative_counts(cls, value: int) -> int:
        if value < 0:
            raise ValueError("transaction counts cannot be negative")
        return value

    @field_validator("observed_at", "source_observed_at", "pair_created_at")
    @classmethod
    def require_aware_datetimes(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("market timestamps must include a timezone")
        return value

    @model_validator(mode="after")
    def validate_identity(self) -> MarketPair:
        if not self.chain_id.strip() or not self.base_mint.strip():
            raise ValueError("chain_id and base_mint are required")
        if self.source_observed_at is not None and self.source_observed_at > self.observed_at:
            raise ValueError("source timestamp cannot be later than local receipt timestamp")
        return self

    @property
    def age_minutes(self) -> Decimal | None:
        if self.pair_created_at is None:
            return None
        seconds = Decimal(str((self.observed_at - self.pair_created_at).total_seconds()))
        return max(D0, seconds / Decimal("60"))

class Signal(BaseModel):
    model_config = ConfigDict(frozen=True)
    mint: str
    symbol: str
    score: int = Field(ge=0, le=100)
    action: DecisionAction
    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    stop_loss_pct: Decimal = Decimal("0.12")
    take_profit_pct: Decimal = Decimal("0.25")

class Position(BaseModel):
    mint: str
    symbol: str
    quantity: Decimal = Field(gt=0)
    entry_price: Decimal = Field(gt=0)
    cost_basis_usd: Decimal = Field(default=D0, ge=0)
    opened_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    stop_price: Decimal = Field(gt=0)
    take_profit_price: Decimal = Field(gt=0)

    @field_validator("quantity", "entry_price", "stop_price", "take_profit_price")
    @classmethod
    def positive_finite_amounts(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value <= 0:
            raise ValueError("position amounts must be finite and positive")
        return value

    @field_validator("cost_basis_usd")
    @classmethod
    def finite_cost_basis(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value < 0:
            raise ValueError("position cost basis must be finite and non-negative")
        return value

    @field_validator("opened_at")
    @classmethod
    def opened_at_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("opened_at must include a timezone")
        return value

class TradeRecord(BaseModel):
    mint: str
    symbol: str
    side: Side
    quantity: Decimal
    price: Decimal
    fee: Decimal
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    reason: str

    @field_validator("quantity", "price")
    @classmethod
    def positive_finite_trade_amounts(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value <= 0:
            raise ValueError("trade quantity and price must be finite and positive")
        return value

    @field_validator("fee")
    @classmethod
    def finite_nonnegative_fee(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value < 0:
            raise ValueError("trade fee must be finite and non-negative")
        return value

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("trade timestamp must include a timezone")
        return value
