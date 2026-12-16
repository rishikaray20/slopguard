"""Fit policy weights and thresholds on the DEV split only (ADR 0009).

Weights: L2-regularised logistic regression with non-negativity (projected gradient descent,
deterministic, pure Python: the data set is small). Signals are oriented so that higher means
riskier, so a negative weight would mean a mis-specified signal; clipping at zero keeps the
guard's short-circuit bound valid. Weights are normalised to sum to 1.

Thresholds: chosen on the normalised score so that at most ``max_false_block`` of benign dev
names are blocked and at most ``max_false_warn`` are warned or blocked.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from slopguard.domain.errors import DomainError
from slopguard.domain.policy import FailureModes, Policy
from slopguard.domain.risk import SignalId


@dataclass(frozen=True, slots=True)
class Example:
    scores: Mapping[SignalId, float]  # unavailable signals are absent (no evidence)
    risky: bool


@dataclass(frozen=True, slots=True)
class FitSettings:
    iterations: int = 2000
    learning_rate: float = 0.5
    l2: float = 0.01
    max_false_block: float = 0.01
    max_false_warn: float = 0.05


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x)) if x >= 0 else math.exp(x) / (1.0 + math.exp(x))


def _require_two_classes(examples: Sequence[Example]) -> None:
    if not examples or len({e.risky for e in examples}) < 2:  # noqa: PLR2004 - two classes
        msg = "fitting needs both risky and benign examples"
        raise DomainError(msg)


def _gradient_step(
    rows: Sequence[Sequence[float]],
    labels: Sequence[float],
    weights: list[float],
    bias: float,
    settings: FitSettings,
) -> float:
    """One projected-gradient step; updates ``weights`` in place and returns the new bias."""
    errors = [
        _sigmoid(bias + math.fsum(w * x for w, x in zip(weights, row, strict=True))) - y
        for row, y in zip(rows, labels, strict=True)
    ]
    for j, weight in enumerate(weights):
        gradient = math.fsum(err * row[j] for err, row in zip(errors, rows, strict=True)) / len(
            rows
        )
        weights[j] = max(0.0, weight - settings.learning_rate * (gradient + settings.l2 * weight))
    return bias - settings.learning_rate * math.fsum(errors) / len(rows)


def fit_weights(
    examples: Sequence[Example], signals: Sequence[SignalId], settings: FitSettings
) -> dict[SignalId, float]:
    _require_two_classes(examples)
    rows = [[e.scores.get(s, 0.0) for s in signals] for e in examples]
    labels = [1.0 if e.risky else 0.0 for e in examples]
    weights, bias = [0.0] * len(signals), 0.0
    for _ in range(settings.iterations):
        bias = _gradient_step(rows, labels, weights, bias, settings)
    total = math.fsum(weights)
    if total <= 0:
        return {s: 1.0 / len(signals) for s in signals}
    return {s: w / total for s, w in zip(signals, weights, strict=True)}


def normalised_score(scores: Mapping[SignalId, float], weights: Mapping[SignalId, float]) -> float:
    return math.fsum(weights.get(s, 0.0) * v for s, v in scores.items()) / math.fsum(
        weights.values()
    )


def threshold_at(benign_scores: Sequence[float], max_rate: float) -> float:
    """Smallest threshold t such that the share of benign scores >= t is at most max_rate."""
    ordered = sorted(benign_scores)
    if not ordered:
        return 1.0
    allowed = math.floor(max_rate * len(ordered))  # benign names allowed at or above t
    if allowed >= len(ordered):
        return 0.0
    above = ordered[len(ordered) - allowed - 1]  # this score must fall below t
    return min(1.0, math.nextafter(above, math.inf))


def fit_policy(
    examples: Sequence[Example],
    signals: Sequence[SignalId],
    settings: FitSettings,
    failure_modes: FailureModes,
) -> Policy:
    weights = fit_weights(examples, signals, settings)
    benign = [normalised_score(e.scores, weights) for e in examples if not e.risky]
    block = threshold_at(benign, settings.max_false_block)
    warn = min(block, threshold_at(benign, settings.max_false_warn))
    return Policy(weights, warn, block, frozenset(), failure_modes)
