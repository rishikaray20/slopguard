"""Registry-metadata signals: age, release/maintainer history and downloads (network tier)."""

import asyncio
from collections.abc import Mapping, Sequence

from slopguard.application.signals import AGE, DOWNLOADS, RELEASE_HISTORY
from slopguard.application.signals.results import scored, unavailable
from slopguard.domain.names import PackageName
from slopguard.domain.package import PackageRef
from slopguard.domain.registry import PackageHistory
from slopguard.domain.risk import Cost, RiskSignalResult, SignalId
from slopguard.domain.scoring import age_score, downloads_score, history_score
from slopguard.ports.registry import DownloadStats, ReleaseHistory, SourceUnavailableError
from slopguard.ports.signals import EvaluationContext


class MemoHistory:
    """Implements ReleaseHistory, remembering answers (and failures) for one guard run.

    The age and release-history signals then share one lookup per name.
    """

    def __init__(self, inner: ReleaseHistory) -> None:
        self._inner = inner
        self._memo: dict[PackageName, asyncio.Task[PackageHistory | None]] = {}

    async def history(self, name: PackageName) -> PackageHistory | None:
        task = self._memo.get(name)
        if task is None:
            task = asyncio.ensure_future(self._inner.history(name))
            self._memo[name] = task
        return await asyncio.shield(task)


class _HistorySignal:
    _signal: SignalId

    def __init__(self, histories: ReleaseHistory) -> None:
        self._histories = histories

    @property
    def id(self) -> SignalId:
        return self._signal

    @property
    def cost(self) -> Cost:
        return Cost.NETWORK

    async def evaluate(
        self, refs: Sequence[PackageRef], context: EvaluationContext
    ) -> Mapping[PackageRef, RiskSignalResult]:
        answers = await asyncio.gather(*(self._one(ref, context) for ref in refs))
        return dict(zip(refs, answers, strict=True))

    async def _one(self, ref: PackageRef, context: EvaluationContext) -> RiskSignalResult:
        try:
            history = await self._histories.history(ref.name)
        except SourceUnavailableError:
            return unavailable(self._signal, "release history unavailable")
        if history is None:
            return scored(self._signal, 1.0, "no release history")
        return self.judge(history.as_of(context.as_of), context)

    def judge(self, history: PackageHistory, context: EvaluationContext) -> RiskSignalResult:
        raise NotImplementedError


class AgeSignal(_HistorySignal):
    _signal = AGE

    def judge(self, history: PackageHistory, context: EvaluationContext) -> RiskSignalResult:
        age = history.age_at(context.as_of)
        days = "unknown age" if age is None else f"first published {age.days} days ago"
        return scored(AGE, age_score(age), days)


class ReleaseHistorySignal(_HistorySignal):
    _signal = RELEASE_HISTORY

    def judge(self, history: PackageHistory, context: EvaluationContext) -> RiskSignalResult:
        del context
        reason = f"{history.release_count} release(s), {history.maintainer_count} maintainer(s)"
        return scored(RELEASE_HISTORY, history_score(history), reason)


class DownloadsSignal:
    def __init__(self, stats: DownloadStats) -> None:
        self._stats = stats

    @property
    def id(self) -> SignalId:
        return DOWNLOADS

    @property
    def cost(self) -> Cost:
        return Cost.NETWORK

    async def evaluate(
        self, refs: Sequence[PackageRef], context: EvaluationContext
    ) -> Mapping[PackageRef, RiskSignalResult]:
        del context
        try:
            counts = await self._stats.downloads([ref.name for ref in refs])
        except SourceUnavailableError:
            return {ref: unavailable(DOWNLOADS, "download statistics unreachable") for ref in refs}
        results: dict[PackageRef, RiskSignalResult] = {}
        for ref in refs:
            count = counts.get(ref.name)
            if count is None:
                results[ref] = unavailable(DOWNLOADS, "no download statistics")
            else:
                weekly = count.weekly
                results[ref] = scored(
                    DOWNLOADS, downloads_score(weekly), f"{weekly:,.0f} downloads/week"
                )
        return results
