"""Deterministic in-memory adapters: offline evaluation, tests and the fake end-to-end run.

Each class implements the same port as its network-backed counterpart and passes the same
contract tests (LSP).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.registry import (
    DownloadCount,
    Existence,
    MaliciousRecord,
    PackageHistory,
    SnapshotCompleteness,
)
from slopguard.ports.registry import SourceUnavailableError
from slopguard.ports.storage import CachedEntry


@dataclass
class FixedClock:
    moment: datetime

    def now(self) -> datetime:
        return self.moment


@dataclass
class InMemoryRegistry:
    """Implements NameExistence, ReleaseHistory and DownloadStats from fixed data.

    ``offline`` simulates an unreachable registry. ``calls`` counts lookups per name so
    tests can assert request economy.
    """

    histories: Mapping[PackageName, PackageHistory]
    weekly_downloads: Mapping[PackageName, int] = field(default_factory=dict)
    offline: bool = False
    calls: dict[PackageName, int] = field(default_factory=dict)

    def _touch(self, name: PackageName) -> None:
        self.calls[name] = self.calls.get(name, 0) + 1
        if self.offline:
            msg = "registry offline (simulated)"
            raise SourceUnavailableError(msg)

    async def exists(self, name: PackageName) -> Existence:
        try:
            self._touch(name)
        except SourceUnavailableError:
            return Existence.UNKNOWN
        return Existence.EXISTS if name in self.histories else Existence.NOT_FOUND

    async def history(self, name: PackageName) -> PackageHistory | None:
        self._touch(name)
        return self.histories.get(name)

    async def downloads(self, names: Sequence[PackageName]) -> Mapping[PackageName, DownloadCount]:
        if self.offline:
            msg = "downloads offline (simulated)"
            raise SourceUnavailableError(msg)
        return {
            n: DownloadCount(n, self.weekly_downloads[n], 7)
            for n in names
            if n in self.weekly_downloads
        }


@dataclass
class InMemoryMaliciousFeed:
    records: Mapping[PackageName, tuple[MaliciousRecord, ...]]
    offline: bool = False

    async def lookup(
        self, names: Sequence[PackageName]
    ) -> Mapping[PackageName, tuple[MaliciousRecord, ...]]:
        if self.offline:
            msg = "feed offline (simulated)"
            raise SourceUnavailableError(msg)
        return {n: self.records[n] for n in names if self.records.get(n)}


@dataclass
class InMemoryKnownNames:
    """Implements KnownNames; ecosystems missing from ``levels`` are PARTIAL."""

    names: frozenset[PackageName]
    levels: Mapping[EcosystemId, SnapshotCompleteness] = field(default_factory=dict)

    def contains(self, name: PackageName) -> bool:
        return name in self.names

    def completeness(self, ecosystem: EcosystemId) -> SnapshotCompleteness:
        return self.levels.get(ecosystem, SnapshotCompleteness.PARTIAL)

    def existence(self, name: PackageName) -> Existence:
        return self.completeness(name.ecosystem).existence(listed=self.contains(name))


@dataclass
class InMemoryLockfileHistory:
    """``names=None`` means the project has no readable history (the signal is unavailable)."""

    names: frozenset[PackageName] | None = None

    def seen_before(self, name: PackageName) -> bool | None:
        return None if self.names is None else name in self.names


@dataclass
class InMemoryMetadataCache:
    entries: dict[tuple[str, str], CachedEntry] = field(default_factory=dict)

    def get(self, namespace: str, key: str) -> CachedEntry | None:
        return self.entries.get((namespace, key))

    def put(self, entry: CachedEntry) -> None:
        self.entries[(entry.namespace, entry.key)] = entry
