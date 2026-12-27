"""Small, dependency-free statistics for the lab."""

from __future__ import annotations

import math
import random
from collections.abc import Sequence


def percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile, ``q`` from 0 to 100."""
    if not values:
        return math.nan
    ordered = sorted(values)
    position = (len(ordered) - 1) * q / 100
    low = math.floor(position)
    high = math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def bootstrap_ratio_ci(
    pairs: Sequence[tuple[float, float]], *, resamples: int = 2000, seed: int = 7
) -> tuple[float, float, float]:
    """Saving of ``after`` against ``before`` as a fraction, with a 95% interval.

    ``pairs`` holds one (before, after) total per repetition. The estimate is one
    minus the ratio of sums, and whole repetitions are resampled, because calls
    inside one session are not independent.
    """
    if not pairs or sum(b for b, _ in pairs) == 0:
        return math.nan, math.nan, math.nan

    def saving(sample: Sequence[tuple[float, float]]) -> float:
        before = sum(b for b, _ in sample)
        return 1 - sum(a for _, a in sample) / before if before else 0.0

    point = saving(pairs)
    if len(pairs) < 2:
        return point, math.nan, math.nan
    rng = random.Random(seed)
    draws = [saving(rng.choices(pairs, k=len(pairs))) for _ in range(resamples)]
    return point, percentile(draws, 2.5), percentile(draws, 97.5)


def bootstrap_mean_ci(
    values: Sequence[float], *, resamples: int = 2000, seed: int = 7
) -> tuple[float, float, float]:
    """Mean with a 95% bootstrap interval."""
    if not values:
        return math.nan, math.nan, math.nan
    mean = sum(values) / len(values)
    if len(values) < 2:
        return mean, math.nan, math.nan
    rng = random.Random(seed)
    draws = [sum(rng.choices(values, k=len(values))) / len(values) for _ in range(resamples)]
    return mean, percentile(draws, 2.5), percentile(draws, 97.5)
