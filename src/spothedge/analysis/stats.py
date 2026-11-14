"""Statistics used by the report, implementing docs/03 section 9 exactly.

* Means are reported with a normal-approximation 95 % CI across seeds **and**
  the worst seed - never the best run alone.
* Policy comparisons are **paired by seed**: the percent change is computed per
  seed and then averaged, with a 10,000-resample bootstrap CI on that mean.
* The discount at which a saving target is reached is found by linear
  interpolation between adjacent swept discounts.

The bootstrap uses a fixed seed so the report is bit-reproducible.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

BOOTSTRAP_RESAMPLES = 10_000
BOOTSTRAP_SEED = 20261114


@dataclass(frozen=True, slots=True)
class Estimate:
    mean: float
    ci_low: float
    ci_high: float
    worst: float
    n: int

    @property
    def half_width(self) -> float:
        return (self.ci_high - self.ci_low) / 2.0

    def to_dict(self, digits: int = 6) -> dict:
        return {
            "mean": round(self.mean, digits),
            "ci95": [round(self.ci_low, digits), round(self.ci_high, digits)],
            "worst": round(self.worst, digits),
            "n": self.n,
        }


def mean_ci(values: Sequence[float], higher_is_better: bool = True) -> Estimate:
    """Mean with a 1.96-sigma CI; ``worst`` is the min (or max if lower is better)."""

    array = np.asarray(values, dtype=float)
    if array.size == 0:
        return Estimate(math.nan, math.nan, math.nan, math.nan, 0)
    mean = float(array.mean())
    half = 1.96 * float(array.std(ddof=1)) / math.sqrt(array.size) if array.size > 1 else 0.0
    worst = float(array.min() if higher_is_better else array.max())
    return Estimate(mean, mean - half, mean + half, worst, int(array.size))


def bootstrap_mean(
    values: Sequence[float],
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
    higher_is_better: bool = True,
) -> Estimate:
    """Mean with a percentile-bootstrap 95 % CI (docs/03 section 9, step 2)."""

    array = np.asarray(values, dtype=float)
    if array.size == 0:
        return Estimate(math.nan, math.nan, math.nan, math.nan, 0)
    mean = float(array.mean())
    worst = float(array.min() if higher_is_better else array.max())
    if array.size == 1 or np.all(array == array[0]):
        return Estimate(mean, mean, mean, worst, int(array.size))
    rng = np.random.default_rng(seed)
    samples = rng.choice(array, size=(resamples, array.size), replace=True).mean(axis=1)
    low, high = np.percentile(samples, [2.5, 97.5])
    return Estimate(mean, float(low), float(high), worst, int(array.size))


def paired_reduction(baseline: Sequence[float], candidate: Sequence[float]) -> np.ndarray:
    """Per-seed fractional reduction ``(baseline - candidate) / baseline``."""

    base = np.asarray(baseline, dtype=float)
    cand = np.asarray(candidate, dtype=float)
    if base.shape != cand.shape:
        raise ValueError("paired series must have the same length (one value per seed)")
    return (base - cand) / base


def threshold_crossing(xs: Sequence[float], ys: Sequence[float], target: float) -> float | None:
    """Smallest x at which the piecewise-linear y(x) reaches ``target``.

    Returns ``xs[0]`` if already reached at the first point and ``None`` if never
    reached inside the swept range (the report then says "above the range").
    """

    points = sorted(zip(xs, ys, strict=True))
    for index, (x, y) in enumerate(points):
        if y >= target:
            if index == 0:
                return float(x)
            x0, y0 = points[index - 1]
            if y == y0:
                return float(x)
            return float(x0 + (target - y0) * (x - x0) / (y - y0))
    return None
