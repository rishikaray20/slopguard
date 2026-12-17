"""Guard policy: weights, thresholds, allow-list and failure-mode defaults (ADR 0006, 0009)."""

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from slopguard.domain.errors import DomainError
from slopguard.domain.names import PackageName
from slopguard.domain.risk import Decision, RiskSignalResult, SignalId


@dataclass(frozen=True, slots=True)
class FailureModes:
    """What to do when a hard fact is known, or when it cannot be known."""

    on_not_found: Decision = Decision.BLOCK
    on_malicious: Decision = Decision.BLOCK
    on_unavailable: Decision = Decision.WARN


@dataclass(frozen=True, slots=True)
class ResolverModes:
    """Install wrappers' resolver mode (ADR 0008 amendment 2).

    ``on_transitive`` is the strictest decision a package gets when only the resolver found it
    (a dependency, not a name the user asked for): WARN turns its BLOCK into WARN.
    ``on_unresolved`` is the decision for a requirement the resolver could not settle without
    running package code (no wheel, a direct reference, a resolver failure).
    """

    on_transitive: Decision = Decision.BLOCK
    on_unresolved: Decision = Decision.BLOCK


@dataclass(frozen=True, slots=True)
class Policy:
    weights: Mapping[SignalId, float]
    warn_threshold: float
    block_threshold: float
    allow_list: frozenset[PackageName] = frozenset()
    failure_modes: FailureModes = field(default_factory=FailureModes)
    resolver: ResolverModes = field(default_factory=ResolverModes)

    def __post_init__(self) -> None:
        if any(w < 0 for w in self.weights.values()):
            msg = "weights must be non-negative (signals are oriented so higher means riskier)"
            raise DomainError(msg)
        if math.fsum(self.weights.values()) <= 0:
            msg = "at least one weight must be positive"
            raise DomainError(msg)
        if not 0.0 <= self.warn_threshold <= self.block_threshold <= 1.0:
            msg = "thresholds must satisfy 0 <= warn <= block <= 1"
            raise DomainError(msg)
        object.__setattr__(self, "weights", MappingProxyType(dict(self.weights)))

    @property
    def total_weight(self) -> float:
        return math.fsum(self.weights.values())

    def weight(self, signal: SignalId) -> float:
        return self.weights.get(signal, 0.0)

    def decide(self, score: float) -> Decision:
        if score >= self.block_threshold:
            return Decision.BLOCK
        if score >= self.warn_threshold:
            return Decision.WARN
        return Decision.ALLOW

    def without(self, signal: SignalId) -> "Policy":
        """Return the same policy with one signal removed (used for ablations)."""
        kept = {k: v for k, v in self.weights.items() if k != signal}
        return Policy(
            kept, self.warn_threshold, self.block_threshold, self.allow_list, self.failure_modes
        )


class ScoreAccumulator:
    """Running weighted sum that knows when the remaining signals can no longer matter.

    With non-negative weights and scores in [0, 1], the final normalised score lies in
    ``[acc / W, (acc + remaining) / W]``. If both ends map to the same decision, evaluation
    can stop early without changing the outcome.
    """

    def __init__(self, policy: Policy, pending: Iterable[SignalId]) -> None:
        self._policy = policy
        self._parts: list[float] = []
        self._pending = set(pending)

    def add(self, result: RiskSignalResult) -> None:
        self._pending.discard(result.signal)
        self._parts.append(self._policy.weight(result.signal) * result.score)

    def skip(self, signal: SignalId) -> None:
        self._pending.discard(signal)

    def settled(self) -> Decision | None:
        # fsum is exactly rounded and order-independent, so these bounds agree bit-for-bit with
        # RiskScore.combine over the same contributions (no float drift at a threshold).
        total = self._policy.total_weight
        remaining = [self._policy.weight(s) for s in self._pending]
        low = self._policy.decide(math.fsum(self._parts) / total)
        high = self._policy.decide(min(1.0, math.fsum([*self._parts, *remaining]) / total))
        return low if low is high else None
