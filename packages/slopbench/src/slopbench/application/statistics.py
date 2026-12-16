"""Statistics for the report: clustered bootstrap CIs, McNemar, Holm, effect sizes.

Rates are ratios of sums over clusters (tasks, or label groups for the guard): every cluster
contributes a numerator and a denominator, and the bootstrap resamples whole clusters with
replacement, so mentions from the same task are never treated as independent. Resampling uses
a seeded generator, so a report is reproducible bit for bit.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from scipy.stats import binomtest

RESAMPLES = 2000
LEVEL = 0.95
SEED = 20261217


@dataclass(frozen=True, slots=True)
class Estimate:
    """A point estimate with a percentile bootstrap interval (NaN when undefined)."""

    value: float
    low: float
    high: float
    numerator: float
    denominator: float
    clusters: int


@dataclass(frozen=True, slots=True)
class Cluster:
    """Per-cluster sums; ``parts`` holds (numerator, denominator) for each compared group."""

    parts: tuple[tuple[float, float], ...]


def _ratio(num: float, den: float) -> float:
    return num / den if den else math.nan


def _interval(samples: np.ndarray, level: float) -> tuple[float, float]:
    finite = samples[np.isfinite(samples)]
    if finite.size == 0:
        return math.nan, math.nan
    tail = (1.0 - level) / 2 * 100
    low, high = np.percentile(finite, [tail, 100 - tail])
    return float(low), float(high)


def _resample_indices(clusters: int, resamples: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.integers(0, clusters, size=(resamples, clusters))


def ratio_estimate(
    clusters: Sequence[tuple[float, float]],
    *,
    resamples: int = RESAMPLES,
    level: float = LEVEL,
    seed: int = SEED,
) -> Estimate:
    """Ratio of sums with a cluster bootstrap interval."""
    if not clusters:
        return Estimate(math.nan, math.nan, math.nan, 0.0, 0.0, 0)
    data = np.asarray(clusters, dtype=float)
    num, den = float(data[:, 0].sum()), float(data[:, 1].sum())
    picks = _resample_indices(len(clusters), resamples, seed)
    with np.errstate(divide="ignore", invalid="ignore"):
        samples = data[picks, 0].sum(axis=1) / data[picks, 1].sum(axis=1)
    low, high = _interval(samples, level)
    return Estimate(_ratio(num, den), low, high, num, den, len(clusters))


def difference_estimate(
    clusters: Sequence[Cluster],
    *,
    resamples: int = RESAMPLES,
    level: float = LEVEL,
    seed: int = SEED,
) -> Estimate:
    """Difference of two ratios (first minus second) over the same clusters (paired design)."""
    if not clusters:
        return Estimate(math.nan, math.nan, math.nan, 0.0, 0.0, 0)
    data = np.asarray([[*c.parts[0], *c.parts[1]] for c in clusters], dtype=float)
    sums = data.sum(axis=0)
    value = _ratio(sums[0], sums[1]) - _ratio(sums[2], sums[3])
    picks = _resample_indices(len(clusters), resamples, seed)
    resampled = data[picks].sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        samples = resampled[:, 0] / resampled[:, 1] - resampled[:, 2] / resampled[:, 3]
    low, high = _interval(samples, level)
    return Estimate(value, low, high, float(sums[0] - sums[2]), float(sums[1]), len(clusters))


@dataclass(frozen=True, slots=True)
class McNemar:
    """Exact McNemar test on discordant pairs: ``b`` = first only, ``c`` = second only."""

    b: int
    c: int
    p_value: float
    odds_ratio: float  # b / c with a 0.5 continuity correction (finite when a cell is 0)


def mcnemar(pairs: Sequence[tuple[bool, bool]]) -> McNemar:
    b = sum(1 for first, second in pairs if first and not second)
    c = sum(1 for first, second in pairs if second and not first)
    p_value = 1.0 if b + c == 0 else float(binomtest(b, b + c, 0.5).pvalue)
    return McNemar(b, c, p_value, (b + 0.5) / (c + 0.5))


def holm(p_values: Mapping[str, float]) -> dict[str, float]:
    """Holm-Bonferroni adjusted p-values (monotone, capped at 1)."""
    ordered = sorted(p_values.items(), key=lambda item: (item[1], item[0]))
    adjusted: dict[str, float] = {}
    running = 0.0
    for rank, (key, p) in enumerate(ordered):
        running = max(running, min(1.0, (len(ordered) - rank) * p))
        adjusted[key] = running
    return adjusted


def cohens_h(first: float, second: float) -> float:
    """Effect size for two proportions: 2 asin(sqrt p1) - 2 asin(sqrt p2)."""
    if math.isnan(first) or math.isnan(second):
        return math.nan
    return 2 * math.asin(math.sqrt(first)) - 2 * math.asin(math.sqrt(second))
