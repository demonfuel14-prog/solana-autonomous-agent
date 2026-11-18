from decimal import Decimal
from pathlib import Path
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SOLANA_AGENT_", env_file=".env", extra="ignore")
    mode: str = "paper"
    starting_balance: Decimal = Decimal("100")
    max_position_pct: Decimal = Decimal("0.05")
    max_open_positions: int = 5
    max_daily_loss_pct: Decimal = Decimal("0.03")
    min_liquidity_usd: Decimal = Decimal("25000")
    min_volume_24h_usd: Decimal = Decimal("50000")
    min_pair_age_minutes: Decimal = Decimal("30")
    scan_interval_seconds: int = 20
    database_path: Path = Path("./data/agent.sqlite3")
    minimum_score: int = 72
    fee_rate: Decimal = Decimal("0.006")
    slippage_rate: Decimal = Decimal("0.01")

    @field_validator("mode")
    @classmethod
    def paper_only(cls, value: str) -> str:
        if value != "paper":
            raise ValueError("only paper mode is supported; live execution is intentionally disabled")
        return value

    @model_validator(mode="after")
    def validate_limits(self):
        if not self.starting_balance.is_finite() or self.starting_balance <= 0:
            raise ValueError("starting_balance must be finite and positive")
        if not (Decimal("0") < self.max_position_pct <= Decimal("0.25")):
            raise ValueError("max_position_pct must be in (0, 0.25]")
        if not (Decimal("0") < self.max_daily_loss_pct <= Decimal("0.20")):
            raise ValueError("max_daily_loss_pct must be in (0, 0.20]")
        if self.max_open_positions < 1 or self.max_open_positions > 50:
            raise ValueError("max_open_positions must be between 1 and 50")
        if self.scan_interval_seconds < 5:
            raise ValueError("scan interval cannot be below 5 seconds")
        if not (0 <= self.minimum_score <= 100):
            raise ValueError("minimum_score must be between 0 and 100")
        for name in ("fee_rate", "slippage_rate"):
            v = getattr(self, name)
            if not v.is_finite() or not (0 <= v < Decimal("0.1")):
                raise ValueError(f"{name} must be finite and in [0, 0.1)")
        return self
