from datetime import datetime, timedelta, timezone
from decimal import Decimal
from solana_agent.config import Settings
from solana_agent.models import MarketPair
from solana_agent.research_cli import build_replay_samples

def test_history_conversion_uses_future_labels_and_transaction_costs():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    history = []
    for index in range(8):
        pair = MarketPair(
            chain_id="solana", pair_address="pair-x", base_mint="mint-x", base_symbol="X",
            price_usd=Decimal("1") + Decimal(index) / Decimal("100"),
            liquidity_usd=Decimal("200000"), volume_24h_usd=Decimal("500000"),
            buys_5m=100, sells_5m=10,
            price_change_5m_pct=Decimal("4"), price_change_1h_pct=Decimal("10"),
            pair_created_at=now - timedelta(hours=3),
            observed_at=now + timedelta(minutes=index),
        )
        history.append(pair.model_dump(mode="json"))
    settings = Settings(fee_rate=Decimal("0.001"), slippage_rate=Decimal("0.002"))
    samples = build_replay_samples(history, settings, horizon_seconds=120)
    assert samples
    assert all(sample.exited_at > sample.entered_at for sample in samples)
    assert samples[0].net_return_pct < Decimal("2")
