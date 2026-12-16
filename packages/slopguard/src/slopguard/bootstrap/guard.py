"""Composition of the guard: the explicit signal registry (open/closed: add a signal here)."""

from dataclasses import dataclass

from slopguard.application.guard import GuardService
from slopguard.application.signals.hard_facts import ExistenceSignal, KnownMaliciousSignal
from slopguard.application.signals.local import (
    CrossEcosystemSignal,
    LockfileHistorySignal,
    TyposquatSignal,
)
from slopguard.application.signals.metadata import (
    AgeSignal,
    DownloadsSignal,
    MemoHistory,
    ReleaseHistorySignal,
)
from slopguard.domain.ecosystem import EcosystemRegistry
from slopguard.domain.policy import Policy
from slopguard.ports.registry import (
    DownloadStats,
    KnownNames,
    LockfileHistory,
    MaliciousPackageFeed,
    NameExistence,
    PopularityIndex,
    ReleaseHistory,
)
from slopguard.ports.signals import RiskSignal
from slopguard.ports.similarity import SimilarNames
from slopguard.ports.storage import Clock


@dataclass(frozen=True, slots=True)
class GuardSources:
    existence: NameExistence
    histories: ReleaseHistory
    feed: MaliciousPackageFeed
    downloads: DownloadStats
    popularity: PopularityIndex
    similar: SimilarNames
    lockfile: LockfileHistory
    known: KnownNames | None = None


def build_signals(
    sources: GuardSources, policy: Policy, ecosystems: EcosystemRegistry
) -> tuple[list[RiskSignal], list[RiskSignal]]:
    """Return (hard, soft) signals. Soft signals are listed cheapest first within a tier."""
    histories = MemoHistory(sources.histories)
    hard: list[RiskSignal] = [
        ExistenceSignal(sources.existence, policy.failure_modes, sources.known),
        KnownMaliciousSignal(sources.feed, policy.failure_modes),
    ]
    soft: list[RiskSignal] = [
        TyposquatSignal(sources.similar, sources.popularity),
        CrossEcosystemSignal(sources.popularity, ecosystems),
        LockfileHistorySignal(sources.lockfile),
        DownloadsSignal(sources.downloads),
        AgeSignal(histories),
        ReleaseHistorySignal(histories),
    ]
    return hard, soft


def build_guard(
    sources: GuardSources, policy: Policy, ecosystems: EcosystemRegistry, clock: Clock
) -> GuardService:
    hard, soft = build_signals(sources, policy, ecosystems)
    return GuardService(hard, soft, policy, clock)
