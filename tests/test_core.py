from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from solana_agent.config import Settings
from solana_agent.models import DecisionAction, MarketPair, Position, Signal
from solana_agent.paper import PaperBroker
from solana_agent.risk import RiskManager
from solana_agent.scoring import MarketScorer


def pair(**overrides):
    now = datetime.now(timezone.utc)
    values = dict(
        chain_id="solana",
        pair_address="pair-1",
        base_mint="mint-1",
        base_symbol="TEST",
        price_usd=Decimal("1"),
        liquidity_usd=Decimal("150000"),
        volume_5m_usd=Decimal("10000"),
        volume_1h_usd=Decimal("50000"),
        volume_24h_usd=Decimal("500000"),
        buys_5m=80,
        sells_5m=20,
        price_change_5m_pct=Decimal("5"),
        price_change_1h_pct=Decimal("15"),
        pair_created_at=now - timedelta(hours=3),
        observed_at=now,
    )
    values.update(overrides)
    return MarketPair(**values)


def test_good_market_scores_buy():
    signal = MarketScorer(Settings()).evaluate(pair())
    assert signal.action == DecisionAction.BUY and signal.score >= 72


@pytest.mark.parametrize(
    "overrides",
    [
        {"price_usd": Decimal("0")},
        {"liquidity_usd": Decimal("1")},
        {"volume_24h_usd": Decimal("1")},
        {"chain_id": "ethereum"},
        {"sells_5m": 100, "buys_5m": 10},
        {"pair_created_at": datetime.now(timezone.utc) - timedelta(minutes=2)},
    ],
)
def test_hard_rejects(overrides):
    assert MarketScorer(Settings()).evaluate(pair(**overrides)).action == DecisionAction.AVOID


@pytest.mark.parametrize(
    "field,value",
    [
        ("price_usd", Decimal("NaN")),
        ("liquidity_usd", Decimal("Infinity")),
        ("volume_24h_usd", Decimal("-1")),
    ],
)
def test_invalid_market_numbers_rejected(field, value):
    with pytest.raises(ValidationError):
        pair(**{field: value})


def test_naive_timestamp_fails_closed_for_age():
    p = pair(pair_created_at=datetime.now())
    assert p.age_minutes is None
    assert "pair age unavailable or timestamp invalid" in MarketScorer(Settings()).evaluate(p).warnings


def test_risk_position_size_and_position_cap():
    settings = Settings(
        starting_balance=Decimal("100"),
        max_position_pct=Decimal("0.05"),
        max_open_positions=2,
    )
    risk = RiskManager(settings)
    assert risk.entry_size(Decimal("100"), 0, Decimal("0")) == Decimal("5.00")
    assert risk.entry_size(Decimal("100"), 2, Decimal("0")) == 0


def test_daily_loss_limit_blocks_new_entries():
    settings = Settings(
        starting_balance=Decimal("100"),
        max_daily_loss_pct=Decimal("0.03"),
    )
    assert RiskManager(settings).entry_size(Decimal("100"), 0, Decimal("-3")) == 0


def test_paper_trade_charges_costs_and_closes_position():
    broker = PaperBroker(
        Settings(
            starting_balance=Decimal("100"),
            fee_rate=Decimal("0.006"),
            slippage_rate=Decimal("0.01"),
        )
    )
    broker.buy("mint-1", "TEST", Decimal("1"), Decimal("5"), "test entry")
    assert broker.cash == Decimal("95") and "mint-1" in broker.positions
    broker.sell("mint-1", Decimal("1.5"), "test exit")
    assert "mint-1" not in broker.positions and broker.cash < Decimal("102.5")
    assert len(broker.trades) == 2


def test_paper_broker_rejects_duplicate_position_and_bad_prices():
    broker = PaperBroker(Settings())
    with pytest.raises(ValueError):
        broker.buy("mint-1", "TEST", Decimal("0"), Decimal("5"), "bad")
    broker.buy("mint-1", "TEST", Decimal("1"), Decimal("5"), "ok")
    with pytest.raises(ValueError):
        broker.buy("mint-1", "TEST", Decimal("1"), Decimal("5"), "duplicate")
    with pytest.raises(ValueError):
        broker.sell("mint-1", Decimal("NaN"), "bad")


def test_exit_checks_stop_and_take_profit():
    position = Position(
        mint="m",
        symbol="T",
        quantity=Decimal("1"),
        entry_price=Decimal("10"),
        stop_price=Decimal("8.8"),
        take_profit_price=Decimal("12.5"),
    )
    assert RiskManager.exit_reason(position, Decimal("8")) == "stop loss triggered"
    assert RiskManager.exit_reason(position, Decimal("13")) == "take profit triggered"
    assert RiskManager.exit_reason(position, Decimal("10")) is None
    assert RiskManager.exit_reason(position, Decimal("NaN")) == "invalid price; fail closed"


def test_live_mode_is_rejected():
    with pytest.raises(ValidationError):
        Settings(mode="live")


def test_risk_caps_order_to_half_percent_of_liquidity():
    settings = Settings(
        starting_balance=Decimal("1000"),
        max_position_pct=Decimal("0.25"),
    )
    market = pair(
        liquidity_usd=Decimal("25000"),
        volume_24h_usd=Decimal("500000"),
    )
    signal = Signal(
        mint=market.base_mint,
        symbol=market.base_symbol,
        score=90,
        action=DecisionAction.BUY,
    )
    allowed, _, size = RiskManager(settings).can_enter(
        signal, market, Decimal("1000"), 0, Decimal("0")
    )
    assert allowed and size == Decimal("125.00")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"starting_balance": Decimal("0")},
        {"max_position_pct": Decimal("0.5")},
        {"max_daily_loss_pct": Decimal("0.5")},
        {"max_open_positions": 0},
        {"scan_interval_seconds": 1},
        {"minimum_score": 101},
        {"fee_rate": Decimal("NaN")},
        {"slippage_rate": Decimal("0.2")},
    ],
)
def test_unsafe_settings_rejected(kwargs):
    with pytest.raises(ValidationError):
        Settings(**kwargs)


def test_realized_pnl_includes_both_entry_and_exit_fees():
    settings = Settings(fee_rate=Decimal("0.01"), slippage_rate=Decimal("0"))
    broker = PaperBroker(settings)
    initial_cash = broker.cash
    buy = broker.buy("mint-fees", "FEE", Decimal("1"), Decimal("10"), "fee accounting")
    assert broker.positions["mint-fees"].cost_basis_usd == Decimal("10")
    assert buy.fee == Decimal("0.10")
    sell = broker.sell("mint-fees", Decimal("1"), "close")
    assert sell.fee == Decimal("0.10")
    assert broker.realized_pnl == Decimal("-0.20")
    assert broker.cash == initial_cash - Decimal("0.20")
