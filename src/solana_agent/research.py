from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Iterable

@dataclass(frozen=True)
class ReplaySample:
    """Point-in-time decision with a later, fully costed outcome label."""
    entered_at: datetime
    exited_at: datetime
    score: int
    net_return_pct: Decimal
    def __post_init__(self) -> None:
        if (self.entered_at.tzinfo is None or self.entered_at.utcoffset() is None
                or self.exited_at.tzinfo is None or self.exited_at.utcoffset() is None):
            raise ValueError("replay timestamps must be timezone-aware")
        if self.exited_at <= self.entered_at:
            raise ValueError("exit must occur after entry")
        if not 0 <= self.score <= 100:
            raise ValueError("score must be between 0 and 100")
        if not self.net_return_pct.is_finite():
            raise ValueError("replay return must be finite")

@dataclass(frozen=True)
class FoldResult:
    validation_start: datetime
    validation_end: datetime
    selected_threshold: int
    training_samples: int
    validation_samples: int
    strategy_mean_return_pct: Decimal
    baseline_mean_return_pct: Decimal
    strategy_win_rate_pct: Decimal

@dataclass(frozen=True)
class ResearchResult:
    folds: tuple[FoldResult, ...]
    holdout_threshold: int
    holdout_samples: int
    holdout_mean_return_pct: Decimal
    holdout_win_rate_pct: Decimal
    baseline_holdout_mean_return_pct: Decimal
    eligible_for_paper_promotion: bool
    warning: str

def _metrics(samples: list[ReplaySample], threshold: int) -> tuple[int, Decimal, Decimal]:
    selected = [sample.net_return_pct for sample in samples if sample.score >= threshold]
    if not selected:
        return 0, Decimal("0"), Decimal("0")
    mean = sum(selected, Decimal("0")) / Decimal(len(selected))
    wins = sum(1 for value in selected if value > 0)
    return len(selected), mean, Decimal(wins) * Decimal("100") / Decimal(len(selected))

def _select_threshold(training: list[ReplaySample], thresholds: tuple[int, ...],
                      min_samples: int, baseline: int) -> int:
    ranked: list[tuple[Decimal, Decimal, int]] = []
    for threshold in thresholds:
        count, mean, win_rate = _metrics(training, threshold)
        if count >= min_samples:
            ranked.append((mean, win_rate, -threshold))
    return -max(ranked)[2] if ranked else baseline

def walk_forward_research(
    samples: Iterable[ReplaySample],
    *,
    baseline_threshold: int = 72,
    thresholds: tuple[int, ...] = (60, 65, 70, 72, 75, 80, 85),
    folds: int = 3,
    holdout_fraction: Decimal = Decimal("0.20"),
    min_training_samples: int = 20,
    min_validation_samples: int = 10,
) -> ResearchResult:
    """Run expanding-window threshold research and reserve a final untouched holdout.

    Outcomes crossing a training/validation boundary are purged. The function returns
    a research proposal only and never edits running strategy or risk settings.
    """
    values = sorted(list(samples), key=lambda item: (item.entered_at, item.exited_at))
    if not 0 < holdout_fraction < 1 or folds < 1:
        raise ValueError("invalid walk-forward configuration")
    if any(threshold < 0 or threshold > 100 for threshold in thresholds):
        raise ValueError("candidate thresholds must be in [0, 100]")
    if len(values) < min_training_samples + min_validation_samples + 5:
        return ResearchResult((), baseline_threshold, 0, Decimal("0"), Decimal("0"),
                              Decimal("0"), False, "insufficient historical sample size")

    holdout_index = int(Decimal(len(values)) * (Decimal("1") - holdout_fraction))
    development, holdout = values[:holdout_index], values[holdout_index:]
    if not development or not holdout:
        return ResearchResult((), baseline_threshold, 0, Decimal("0"), Decimal("0"),
                              Decimal("0"), False, "empty development or holdout partition")

    results: list[FoldResult] = []
    step = max(1, len(development) // (folds + 1))
    for fold_index in range(folds):
        start_index = step * (fold_index + 1)
        end_index = min(len(development), start_index + step)
        if end_index <= start_index:
            continue
        validation_start = development[start_index].entered_at
        validation_end = (development[end_index].entered_at if end_index < len(development)
                          else development[-1].exited_at)
        training = [sample for sample in development[:start_index]
                    if sample.exited_at <= validation_start]
        validation = [sample for sample in development[start_index:end_index]
                      if sample.exited_at <= validation_end]
        if len(training) < min_training_samples or len(validation) < min_validation_samples:
            continue
        selected = _select_threshold(training, thresholds, min_training_samples,
                                     baseline_threshold)
        count, mean, win_rate = _metrics(validation, selected)
        _, baseline_mean, _ = _metrics(validation, baseline_threshold)
        results.append(FoldResult(validation_start, validation_end, selected, len(training),
                                  count, mean, baseline_mean, win_rate))

    holdout_start = holdout[0].entered_at
    final_training = [sample for sample in development if sample.exited_at <= holdout_start]
    selected_final = _select_threshold(final_training, thresholds, min_training_samples,
                                       baseline_threshold)
    count, mean, win_rate = _metrics(holdout, selected_final)
    _, baseline_mean, _ = _metrics(holdout, baseline_threshold)
    eligible = (
        count >= min_validation_samples and mean > baseline_mean and mean > 0
        and win_rate >= Decimal("50") and bool(results)
        and all(fold.strategy_mean_return_pct >= fold.baseline_mean_return_pct for fold in results)
    )
    warning = ("Research proposal only. No running strategy settings are modified; promotion "
               "requires a longer forward paper trial, regime analysis, and independent review.")
    return ResearchResult(tuple(results), selected_final, count, mean, win_rate,
                          baseline_mean, eligible, warning)
