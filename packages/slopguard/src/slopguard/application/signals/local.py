"""Local signals: answered from in-memory indexes, no network (cheapest tier)."""

from collections.abc import Mapping, Sequence

from slopguard.application.signals import CROSS_ECOSYSTEM, LOCKFILE_HISTORY, TYPOSQUAT
from slopguard.application.signals.results import scored, unavailable
from slopguard.domain.ecosystem import EcosystemRegistry
from slopguard.domain.package import PackageRef
from slopguard.domain.risk import Cost, RiskSignalResult, SignalId
from slopguard.domain.scoring import similarity_score
from slopguard.ports.registry import LockfileHistory, PopularityIndex
from slopguard.ports.signals import EvaluationContext
from slopguard.ports.similarity import SimilarNames

CROSS_ECOSYSTEM_SCORE = 0.8


class _LocalSignal:
    _signal: SignalId

    @property
    def id(self) -> SignalId:
        return self._signal

    @property
    def cost(self) -> Cost:
        return Cost.LOCAL

    async def evaluate(
        self, refs: Sequence[PackageRef], context: EvaluationContext
    ) -> Mapping[PackageRef, RiskSignalResult]:
        del context
        return {ref: self.judge(ref) for ref in refs}

    def judge(self, ref: PackageRef) -> RiskSignalResult:
        raise NotImplementedError


class TyposquatSignal(_LocalSignal):
    _signal = TYPOSQUAT

    def __init__(self, similar: SimilarNames, popularity: PopularityIndex) -> None:
        self._similar = similar
        self._popularity = popularity

    def judge(self, ref: PackageRef) -> RiskSignalResult:
        if self._popularity.rank(ref.name) is not None:
            return scored(TYPOSQUAT, 0.0, "is itself a popular package")
        nearest = self._similar.nearest(ref.name, 1)
        if not nearest:
            return scored(TYPOSQUAT, 0.0, "not similar to a popular package")
        best = nearest[0]
        score = similarity_score(best.similarity, best.edit_distance)
        return scored(TYPOSQUAT, score, f"looks like popular package '{best.name.value}'")


class CrossEcosystemSignal(_LocalSignal):
    """A name popular in another ecosystem but not here: models often mix ecosystems up."""

    _signal = CROSS_ECOSYSTEM

    def __init__(self, popularity: PopularityIndex, ecosystems: EcosystemRegistry) -> None:
        self._popularity = popularity
        self._ecosystems = ecosystems

    def judge(self, ref: PackageRef) -> RiskSignalResult:
        if self._popularity.rank(ref.name) is not None:
            return scored(CROSS_ECOSYSTEM, 0.0, "popular in its own ecosystem")
        for other in self._ecosystems:
            if other.id == ref.ecosystem or not other.is_valid(ref.name.value):
                continue
            if self._popularity.rank(other.name(ref.name.value)) is not None:
                return scored(
                    CROSS_ECOSYSTEM, CROSS_ECOSYSTEM_SCORE, f"a popular {other.id} package name"
                )
        return scored(CROSS_ECOSYSTEM, 0.0, "no cross-ecosystem match")


class LockfileHistorySignal(_LocalSignal):
    _signal = LOCKFILE_HISTORY

    def __init__(self, history: LockfileHistory) -> None:
        self._history = history

    def judge(self, ref: PackageRef) -> RiskSignalResult:
        seen = self._history.seen_before(ref.name)
        if seen is None:
            return unavailable(LOCKFILE_HISTORY, "no project history")
        if seen:
            return scored(LOCKFILE_HISTORY, 0.0, "already used by this project")
        return scored(LOCKFILE_HISTORY, 1.0, "new to this project")
