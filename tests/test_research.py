from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from solana_agent.research import ReplaySample, walk_forward_research

def make_samples(count=120):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    result = []
    for index in range(count):
        entered = start + timedelta(days=index)
        score = 85 if index % 5 else 75
        outcome = Decimal("1.2") if score >= 80 else Decimal("-0.8")
        result.append(ReplaySample(entered, entered + timedelta(minutes=30), score, outcome))
    return result

def test_walk_forward_research_keeps_final_holdout_and_returns_proposal_only():
    result = walk_forward_research(make_samples())
    assert result.holdout_samples > 0
    assert result.holdout_mean_return_pct > result.baseline_holdout_mean_return_pct
    assert result.holdout_threshold == 80
    assert result.eligible_for_paper_promotion
    assert "Research proposal only" in result.warning

def test_walk_forward_research_fails_closed_on_small_history():
    result = walk_forward_research(make_samples(12), min_training_samples=20)
    assert not result.eligible_for_paper_promotion
    assert result.holdout_samples == 0

def test_replay_sample_rejects_naive_or_inverted_times():
    start = datetime(2026, 1, 1)
    with pytest.raises(ValueError):
        ReplaySample(start, start + timedelta(minutes=1), 80, Decimal("1"))
    aware = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        ReplaySample(aware, aware, 80, Decimal("1"))
