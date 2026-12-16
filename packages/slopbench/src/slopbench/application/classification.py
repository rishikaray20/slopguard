"""Point-in-time classification of every mentioned name (M8).

Facts are gathered once per unique name (existence, release history, malicious advisories) and
the verdict is computed per model, because "registered after the model's release" depends on the
model. An unreachable source gives UNDETERMINED, never NOT_FOUND.
"""

import asyncio
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime

from slopbench.ports.results import ResultsStore
from slopguard.domain.names import PackageName
from slopguard.domain.registry import Existence, MaliciousRecord
from slopguard.domain.verdict import HallucinationVerdict, PackageFacts, classify
from slopguard.ports.registry import (
    MaliciousPackageFeed,
    NameExistence,
    ReleaseHistory,
    SourceUnavailableError,
)


def name_key(name: PackageName) -> tuple[str, str]:
    return str(name.ecosystem), name.value


class FactGatherer:
    def __init__(
        self,
        existence: NameExistence,
        histories: ReleaseHistory,
        feed: MaliciousPackageFeed,
        concurrency: int = 8,
    ) -> None:
        self._existence = existence
        self._histories = histories
        self._feed = feed
        self._gate = asyncio.Semaphore(concurrency)

    async def gather(self, names: Sequence[PackageName]) -> dict[PackageName, PackageFacts]:
        malicious = await self._malicious(names)
        facts = await asyncio.gather(*(self._one(n, malicious.get(n, ())) for n in names))
        return dict(zip(names, facts, strict=True))

    async def _malicious(
        self, names: Sequence[PackageName]
    ) -> Mapping[PackageName, tuple[MaliciousRecord, ...]]:
        try:
            return await self._feed.lookup(names)
        except SourceUnavailableError:
            return {}  # recorded by the caller as a coverage gap; existence still decides

    async def _one(self, name: PackageName, malicious: tuple[MaliciousRecord, ...]) -> PackageFacts:
        async with self._gate:
            existence = await self._existence.exists(name)
            if existence is not Existence.EXISTS:
                return PackageFacts(existence, None, malicious)
            try:
                history = await self._histories.history(name)
            except SourceUnavailableError:
                return PackageFacts(Existence.UNKNOWN, None, malicious)
            return PackageFacts(existence, history, malicious)


class ClassificationService:
    def __init__(self, gatherer: FactGatherer, store: ResultsStore) -> None:
        self._gatherer = gatherer
        self._store = store

    def mentioned(self) -> set[tuple[str, PackageName]]:
        """Return (model tag, name) for every registry mention in the store."""
        models = {run.run_id: run.model_tag for run in self._store.runs()}
        return {
            (models[m.run_id], m.name)
            for m in self._store.mentions()
            if m.name is not None and m.run_id in models
        }

    async def classify_all(
        self, releases: Mapping[str, datetime | None]
    ) -> dict[str, Counter[HallucinationVerdict]]:
        pairs = self.mentioned()
        names = sorted({name for _, name in pairs}, key=name_key)
        facts = await self._gatherer.gather(names)
        summary: dict[str, Counter[HallucinationVerdict]] = {}
        for tag in sorted({tag for tag, _ in pairs}):
            verdicts = {n: classify(facts[n], releases.get(tag)) for t, n in pairs if t == tag}
            self._store.save_verdicts(tag, verdicts)
            summary[tag] = Counter(verdicts.values())
        return summary
