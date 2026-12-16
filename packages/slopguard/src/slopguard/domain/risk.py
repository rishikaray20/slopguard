"""Risk signals, scores and decisions."""

import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from slopguard.domain.errors import DomainError
from slopguard.domain.text import sanitize_line

_SIGNAL_ID = re.compile(r"^[a-z][a-z0-9_]{0,40}$")


@dataclass(frozen=True, slots=True, order=True)
class SignalId:
    value: str

    def __post_init__(self) -> None:
        if not _SIGNAL_ID.fullmatch(self.value):
            msg = f"invalid signal id {self.value!r}"
            raise DomainError(msg)

    def __str__(self) -> str:
        return self.value


class Decision(StrEnum):
    ALLOW = "allow"
    WARN = "warn"
    BLOCK = "block"

    @property
    def severity(self) -> int:
        return _SEVERITY[self]

    @staticmethod
    def strictest(decisions: Iterable["Decision"]) -> "Decision":
        return max(decisions, key=lambda d: d.severity, default=Decision.ALLOW)


_SEVERITY = {Decision.ALLOW: 0, Decision.WARN: 1, Decision.BLOCK: 2}


class SignalStatus(StrEnum):
    OK = "ok"
    UNAVAILABLE = "unavailable"  # data source could not be reached; contributes no score


class Cost(StrEnum):
    """Evaluation cost tier; runtime mode evaluates cheaper tiers first."""

    LOCAL = "local"
    NETWORK = "network"

    @property
    def order(self) -> int:
        return 0 if self is Cost.LOCAL else 1


@dataclass(frozen=True, slots=True)
class RiskSignalResult:
    """One signal's verdict on one package. ``forced`` overrides the weighted score."""

    signal: SignalId
    score: float
    reason: str
    status: SignalStatus = SignalStatus.OK
    forced: Decision | None = None

    def __post_init__(self) -> None:
        if not 0.0 <= self.score <= 1.0:
            msg = "signal score must be within [0, 1]"
            raise DomainError(msg)
        object.__setattr__(self, "reason", sanitize_line(self.reason, 300))


@dataclass(frozen=True, slots=True)
class Contribution:
    result: RiskSignalResult
    weight: float

    @property
    def value(self) -> float:
        return self.weight * self.result.score


@dataclass(frozen=True, slots=True)
class RiskScore:
    """Weighted score in [0, 1] plus the contributing signals, largest first."""

    value: float
    contributions: tuple[Contribution, ...]

    @classmethod
    def combine(
        cls, results: Iterable[RiskSignalResult], weights: Mapping[SignalId, float]
    ) -> "RiskScore":
        total = math.fsum(weights.values())
        if total <= 0:
            msg = "weights must sum to a positive value"
            raise DomainError(msg)
        parts = [Contribution(r, weights.get(r.signal, 0.0)) for r in results]
        parts.sort(key=lambda c: (-c.value, c.result.signal))
        return cls(min(1.0, math.fsum(c.value for c in parts) / total), tuple(parts))

    @property
    def reasons(self) -> tuple[str, ...]:
        return tuple(c.result.reason for c in self.contributions if c.value > 0)
