"""The risk-signal port evaluated by the guard."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from slopguard.domain.package import PackageRef
from slopguard.domain.risk import Cost, RiskSignalResult, SignalId


@dataclass(frozen=True, slots=True)
class EvaluationContext:
    """``as_of`` bounds every time-dependent feature (point-in-time, no future leakage)."""

    as_of: datetime


class RiskSignal(Protocol):
    @property
    def id(self) -> SignalId: ...

    @property
    def cost(self) -> Cost: ...

    async def evaluate(
        self, refs: Sequence[PackageRef], context: EvaluationContext
    ) -> Mapping[PackageRef, RiskSignalResult]:
        """Evaluate a batch of refs (lets network signals batch their requests)."""
        ...
