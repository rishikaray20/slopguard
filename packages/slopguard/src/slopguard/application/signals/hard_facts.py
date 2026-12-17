"""Hard-fact signals: they can force a decision (failure modes) and are never short-circuited."""

import asyncio
from collections.abc import Mapping, Sequence

from slopguard.application.signals import EXISTENCE, KNOWN_MALICIOUS
from slopguard.application.signals.results import scored, unavailable
from slopguard.domain.package import PackageRef
from slopguard.domain.policy import FailureModes
from slopguard.domain.registry import Existence
from slopguard.domain.risk import Cost, RiskSignalResult, SignalId
from slopguard.ports.registry import (
    KnownNames,
    MaliciousPackageFeed,
    NameExistence,
    SourceUnavailableError,
)
from slopguard.ports.signals import EvaluationContext


class ExistenceSignal:
    """Report whether the name exists on the registry.

    A local snapshot answers "exists" without a request. Only that answer is used: a partial
    snapshot (npm) can never say NOT_FOUND (``KnownNames.existence``), and even a complete one
    is confirmed online, because snapshots age.
    """

    def __init__(
        self, existence: NameExistence, failure: FailureModes, known: KnownNames | None = None
    ) -> None:
        self._existence = existence
        self._failure = failure
        self._known = known

    @property
    def id(self) -> SignalId:
        return EXISTENCE

    @property
    def cost(self) -> Cost:
        return Cost.NETWORK

    async def evaluate(
        self, refs: Sequence[PackageRef], context: EvaluationContext
    ) -> Mapping[PackageRef, RiskSignalResult]:
        del context
        answers = await asyncio.gather(*(self._lookup(ref) for ref in refs))
        return dict(zip(refs, answers, strict=True))

    async def _lookup(self, ref: PackageRef) -> RiskSignalResult:
        if self._known is not None and self._known.existence(ref.name) is Existence.EXISTS:
            return scored(EXISTENCE, 0.0, "listed in the registry snapshot")
        found = await self._existence.exists(ref.name)
        if found is Existence.EXISTS:
            return scored(EXISTENCE, 0.0, "exists on the registry")
        if found is Existence.NOT_FOUND:
            result = scored(EXISTENCE, 1.0, "does not exist on the registry")
            return RiskSignalResult(
                result.signal, 1.0, result.reason, forced=self._failure.on_not_found
            )
        return unavailable(EXISTENCE, "registry unreachable", self._failure.on_unavailable)


class KnownMaliciousSignal:
    def __init__(self, feed: MaliciousPackageFeed, failure: FailureModes) -> None:
        self._feed = feed
        self._failure = failure

    @property
    def id(self) -> SignalId:
        return KNOWN_MALICIOUS

    @property
    def cost(self) -> Cost:
        return Cost.NETWORK

    async def evaluate(
        self, refs: Sequence[PackageRef], context: EvaluationContext
    ) -> Mapping[PackageRef, RiskSignalResult]:
        del context
        try:
            records = await self._feed.lookup([ref.name for ref in refs])
        except SourceUnavailableError:
            return {
                ref: unavailable(KNOWN_MALICIOUS, "malicious-package feed unreachable")
                for ref in refs
            }
        results: dict[PackageRef, RiskSignalResult] = {}
        for ref in refs:
            found = records.get(ref.name, ())
            if not found:
                results[ref] = scored(KNOWN_MALICIOUS, 0.0, "no malicious-package advisory")
                continue
            ids = ", ".join(r.advisory_id for r in found[:3])
            results[ref] = RiskSignalResult(
                KNOWN_MALICIOUS, 1.0, f"known malicious ({ids})", forced=self._failure.on_malicious
            )
        return results
