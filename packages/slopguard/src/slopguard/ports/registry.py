"""Small, role-specific registry ports (ISP): consumers depend only on what they use."""

from collections.abc import Mapping, Sequence
from typing import Protocol

from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.registry import (
    DownloadCount,
    Existence,
    MaliciousRecord,
    PackageHistory,
    PopularityEntry,
)


class SourceUnavailableError(Exception):
    """A data source could not answer (network down, rate-limited past retries, bad reply)."""


class NameExistence(Protocol):
    async def exists(self, name: PackageName) -> Existence: ...


class ReleaseHistory(Protocol):
    async def history(self, name: PackageName) -> PackageHistory | None:
        """Return the history, or ``None`` when the package does not exist."""
        ...


class DownloadStats(Protocol):
    async def downloads(self, names: Sequence[PackageName]) -> Mapping[PackageName, DownloadCount]:
        """Return counts for the names the source knows; unknown names are omitted."""
        ...


class PopularityIndex(Protocol):
    """In-memory view of the most-downloaded packages, built once per process."""

    def entries(self, ecosystem: EcosystemId) -> Sequence[PopularityEntry]: ...

    def rank(self, name: PackageName) -> int | None: ...


class MaliciousPackageFeed(Protocol):
    async def lookup(
        self, names: Sequence[PackageName]
    ) -> Mapping[PackageName, tuple[MaliciousRecord, ...]]:
        """Return advisories per name; names with none are omitted."""
        ...


class KnownNames(Protocol):
    """Offline set of names known to exist (the registry snapshot) for O(1) checks."""

    def contains(self, name: PackageName) -> bool: ...

    def covers(self, ecosystem: EcosystemId) -> bool:
        """Return True when the snapshot is complete for the ecosystem (absence is meaningful)."""
        ...


class LockfileHistory(Protocol):
    """Names the project has installed before (from current and previous lockfiles)."""

    def seen_before(self, name: PackageName) -> bool | None:
        """Return None when the project has no readable history (not a repository)."""
        ...
