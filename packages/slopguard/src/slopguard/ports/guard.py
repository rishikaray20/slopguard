"""The guard as a port: what delivery surfaces and the research harness call."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from slopguard.domain.package import PackageRef
from slopguard.domain.policy import Policy
from slopguard.domain.risk import Decision, RiskScore, RiskSignalResult, SignalId


class Mode(StrEnum):
    RUNTIME = "runtime"
    EXHAUSTIVE = "exhaustive"


@dataclass(frozen=True, slots=True)
class Assessment:
    ref: PackageRef
    decision: Decision
    score: RiskScore
    results: tuple[RiskSignalResult, ...]
    skipped: tuple[SignalId, ...] = ()
    allow_listed: bool = False

    @property
    def reasons(self) -> tuple[str, ...]:
        forced = tuple(r.reason for r in self.results if r.forced is not None)
        return forced + tuple(r for r in self.score.reasons if r not in forced)


class PackageAssessor(Protocol):
    @property
    def policy(self) -> Policy: ...

    async def assess(
        self, refs: Iterable[PackageRef], mode: Mode = Mode.RUNTIME, as_of: datetime | None = None
    ) -> list[Assessment]: ...
