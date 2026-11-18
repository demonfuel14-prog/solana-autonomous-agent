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
    max_market_data_age_seconds: int = 90
    max_discovery_tokens: int = 300
    discovery_workers: int = 4
    max_price_impact_pct: Decimal = Decimal("3")
    require_jupiter_quote: bool = True
    enable_gecko_verification: bool = True
    max_secondary_price_deviation_pct: Decimal = Decimal("8")
    jupiter_api_key: str | None = None
    dashboard_host: str = "127.0.0.1"
    dashboard_port: int = 8765

    @field_validator("mode")
    @classmethod
    def paper_only(cls, value: str) -> str:
        if value != "paper":
            raise ValueError("only paper mode is supported; live execution is intentionally disabled")
        return value

    @field_validator("dashboard_host")
    @classmethod
    def loopback_dashboard_only(cls, value: str) -> str:
        if value not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("dashboard_host must be a loopback address")
        return value

    @model_validator(mode="after")
    def validate_limits(self):
        if not self.starting_balance.is_finite() or self.starting_balance <= 0:
            raise ValueError("starting_balance must be finite and positive")
        if not (Decimal("0") < self.max_position_pct <= Decimal("0.25")):
            raise ValueError("max_position_pct must be in (0, 0.25]")
        if not (Decimal("0") < self.max_daily_loss_pct <= Decimal("0.20")):
            raise ValueError("max_daily_loss_pct must be in (0, 0.20]")
        if not 1 <= self.max_open_positions <= 50:
            raise ValueError("max_open_positions must be between 1 and 50")
        if self.scan_interval_seconds < 5:
            raise ValueError("scan interval cannot be below 5 seconds")
        if not 0 <= self.minimum_score <= 100:
            raise ValueError("minimum_score must be between 0 and 100")
        if not 5 <= self.max_market_data_age_seconds <= 3600:
            raise ValueError("max_market_data_age_seconds must be between 5 and 3600")
        if not 1 <= self.max_discovery_tokens <= 500:
            raise ValueError("max_discovery_tokens must be between 1 and 500")
        if not 1 <= self.discovery_workers <= 8:
            raise ValueError("discovery_workers must be between 1 and 8")
        if not self.max_price_impact_pct.is_finite() or not 0 < self.max_price_impact_pct <= 20:
            raise ValueError("max_price_impact_pct must be finite and in (0, 20]")
        if not self.max_secondary_price_deviation_pct.is_finite() or not 0 <= self.max_secondary_price_deviation_pct <= 100:
            raise ValueError("max_secondary_price_deviation_pct must be in [0, 100]")
        if not 1024 <= self.dashboard_port <= 65535:
            raise ValueError("dashboard_port must be between 1024 and 65535")
        for name in ("fee_rate", "slippage_rate"):
            value = getattr(self, name)
            if not value.is_finite() or not 0 <= value < Decimal("0.1"):
                raise ValueError(f"{name} must be finite and in [0, 0.1)")
        return self
