from datetime import datetime, timedelta, timezone
from decimal import Decimal
import random

from solana_agent.config import Settings
from solana_agent.models import MarketPair
from solana_agent.scoring import MarketScorer


def test_two_thousand_random_market_inputs_never_escape_score_range():
    rng = random.Random(20261118)
    scorer = MarketScorer(Settings())
    now = datetime.now(timezone.utc)
    for index in range(2000):
        market = MarketPair(
            chain_id="solana",
            pair_address=f"p{index}",
            base_mint=f"m{index}",
            base_symbol="RND",
            price_usd=Decimal(str(rng.uniform(0.000001, 100))),
            liquidity_usd=Decimal(str(rng.uniform(0, 2_000_000))),
            volume_5m_usd=Decimal(str(rng.uniform(0, 100_000))),
            volume_1h_usd=Decimal(str(rng.uniform(0, 500_000))),
            volume_24h_usd=Decimal(str(rng.uniform(0, 5_000_000))),
            buys_5m=rng.randrange(0, 1000),
            sells_5m=rng.randrange(0, 1000),
            price_change_5m_pct=Decimal(str(rng.uniform(-99, 500))),
            price_change_1h_pct=Decimal(str(rng.uniform(-99, 1000))),
            pair_created_at=now - timedelta(minutes=rng.randrange(0, 30000)),
            observed_at=now,
        )
        result = scorer.evaluate(market)
        assert 0 <= result.score <= 100 and result.mint == market.base_mint


def test_score_is_deterministic_for_same_snapshot():
    now = datetime.now(timezone.utc)
    market = MarketPair(
        chain_id="solana",
        pair_address="p",
        base_mint="m",
        price_usd=Decimal("1"),
        liquidity_usd=Decimal("150000"),
        volume_24h_usd=Decimal("500000"),
        buys_5m=100,
        sells_5m=20,
        price_change_5m_pct=Decimal("4"),
        price_change_1h_pct=Decimal("12"),
        pair_created_at=now - timedelta(hours=2),
        observed_at=now,
    )
    scorer = MarketScorer(Settings())
    assert scorer.evaluate(market).model_dump() == scorer.evaluate(market).model_dump()
