from __future__ import annotations
import argparse
import json
from bisect import bisect_left
from collections import defaultdict
from decimal import Decimal
from .config import Settings
from .journal import Journal
from .models import MarketPair
from .research import ReplaySample, walk_forward_research
from .scoring import MarketScorer

def build_replay_samples(history: list[dict[str, object]], settings: Settings,
                         horizon_seconds: int = 180) -> list[ReplaySample]:
    if not 30 <= horizon_seconds <= 86400:
        raise ValueError("horizon must be between 30 seconds and 24 hours")
    grouped: dict[str, list[MarketPair]] = defaultdict(list)
    for raw in history:
        pair = MarketPair.model_validate(raw)
        grouped[pair.base_mint].append(pair)
    scorer = MarketScorer(settings)
    fixed_cost_pct = (settings.fee_rate * 2 + settings.slippage_rate * 2) * Decimal("100")
    samples: list[ReplaySample] = []
    for observations in grouped.values():
        observations.sort(key=lambda item: item.observed_at)
        timestamps = [item.observed_at.timestamp() for item in observations]
        for index, entry in enumerate(observations):
            target_index = bisect_left(timestamps, entry.observed_at.timestamp() + horizon_seconds,
                                       lo=index + 1)
            if target_index >= len(observations):
                continue
            target = observations[target_index]
            if entry.price_usd <= 0 or target.price_usd <= 0:
                continue
            signal = scorer.evaluate(entry)
            gross_return = (target.price_usd / entry.price_usd - Decimal("1")) * Decimal("100")
            samples.append(ReplaySample(entry.observed_at, target.observed_at,
                                        signal.score, gross_return - fixed_cost_pct))
    return sorted(samples, key=lambda item: (item.entered_at, item.exited_at))

def main() -> None:
    parser = argparse.ArgumentParser(description="Run walk-forward research on the local market journal")
    parser.add_argument("--limit", type=int, default=100000)
    parser.add_argument("--horizon-seconds", type=int, default=180)
    args = parser.parse_args()
    settings = Settings()
    journal = Journal(settings.database_path)
    try:
        samples = build_replay_samples(journal.observation_history(args.limit), settings,
                                       args.horizon_seconds)
        result = walk_forward_research(samples)
        print(json.dumps({"samples": len(samples), "result": result,
                          "promotion": "research-only; no strategy settings were modified"},
                         default=str, indent=2))
    finally:
        journal.close()

if __name__ == "__main__":
    main()
