"""Facts about packages as reported by registries and feeds, with point-in-time views."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum

from slopguard.domain.errors import DomainError
from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.text import sanitize_line


def _require_aware(moment: datetime, label: str) -> None:
    if moment.tzinfo is None or moment.utcoffset() is None:
        msg = f"{label} must be timezone-aware"
        raise DomainError(msg)


class Existence(StrEnum):
    EXISTS = "exists"
    NOT_FOUND = "not-found"
    UNKNOWN = "unknown"  # the registry could not be asked (offline, rate-limited, error)


@dataclass(frozen=True, slots=True, order=True)
class Release:
    uploaded_at: datetime
    version: str

    def __post_init__(self) -> None:
        _require_aware(self.uploaded_at, "release time")
        if not self.version or len(self.version) > 128:  # noqa: PLR2004 - sanity cap on registry data
            msg = "release version must be 1-128 characters"
            raise DomainError(msg)


@dataclass(frozen=True, slots=True)
class PackageHistory:
    """Release and maintainer history. Views at a past moment drop anything later."""

    name: PackageName
    releases: tuple[Release, ...]
    maintainer_count: int
    created_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.maintainer_count < 0:
            msg = "maintainer count cannot be negative"
            raise DomainError(msg)
        if self.created_at is not None:
            _require_aware(self.created_at, "creation time")
        object.__setattr__(self, "releases", tuple(sorted(self.releases)))

    @property
    def first_seen(self) -> datetime | None:
        candidates = [r.uploaded_at for r in self.releases[:1]]
        if self.created_at is not None:
            candidates.append(self.created_at)
        return min(candidates, default=None)

    def as_of(self, moment: datetime) -> "PackageHistory":
        _require_aware(moment, "as-of time")
        created = self.created_at if self.created_at and self.created_at <= moment else None
        kept = tuple(r for r in self.releases if r.uploaded_at <= moment)
        return PackageHistory(self.name, kept, self.maintainer_count, created)

    def age_at(self, moment: datetime) -> timedelta | None:
        first = self.as_of(moment).first_seen
        return None if first is None else moment - first

    @property
    def release_count(self) -> int:
        return len(self.releases)


@dataclass(frozen=True, slots=True)
class DownloadCount:
    name: PackageName
    count: int
    period_days: int

    def __post_init__(self) -> None:
        if self.count < 0 or self.period_days <= 0:
            msg = "download counts must be non-negative over a positive period"
            raise DomainError(msg)

    @property
    def weekly(self) -> float:
        return self.count * 7 / self.period_days


@dataclass(frozen=True, slots=True)
class MaliciousRecord:
    """An advisory saying a package is malicious (OpenSSF ``MAL-`` ids via OSV)."""

    advisory_id: str
    name: PackageName
    summary: str = ""
    published: datetime | None = None

    def __post_init__(self) -> None:
        if not self.advisory_id or self.advisory_id != sanitize_line(self.advisory_id, 64):
            msg = "advisory id must be short printable text"
            raise DomainError(msg)
        object.__setattr__(self, "summary", sanitize_line(self.summary, 300))


@dataclass(frozen=True, slots=True)
class PopularityEntry:
    name: PackageName
    rank: int
    downloads: int = 0

    def __post_init__(self) -> None:
        if self.rank < 1 or self.downloads < 0:
            msg = "rank starts at 1 and downloads cannot be negative"
            raise DomainError(msg)


class SnapshotCompleteness(StrEnum):
    """How much of a registry a name snapshot lists (ADR 0004)."""

    COMPLETE = "complete"  # one listing of every name (PyPI simple index): absence is meaningful
    NEAR_COMPLETE = "near-complete"  # full listing walk, but what the registry counts is unverified
    PARTIAL = "partial"  # seeds and names seen (npm): a sample of the registry

    def existence(self, *, listed: bool) -> Existence:
        """Answer existence from a snapshot lookup.

        Invariant: only a complete snapshot can say NOT_FOUND. Any other snapshot can confirm a
        name that it lists; absence from it says nothing, so the answer is UNKNOWN.
        """
        if listed:
            return Existence.EXISTS
        return Existence.NOT_FOUND if self is SnapshotCompleteness.COMPLETE else Existence.UNKNOWN


COVERAGE_LABEL = "estimated"  # coverage shares rest on the registry's own count (npm NL17)


@dataclass(frozen=True, slots=True)
class RegistryTotal:
    """The registry's own count of its entries, read when the snapshot was taken.

    It is the denominator of the coverage share. It is an estimate: npm's ``doc_count`` may
    include deleted or unpublished packages (UNVERIFIED, docs/verification/npm-listing.md NL17).
    """

    count: int
    basis: str

    def __post_init__(self) -> None:
        if self.count <= 0:
            msg = "a registry total must be positive"
            raise DomainError(msg)
        basis = sanitize_line(self.basis, 200)
        if not basis:
            msg = "a registry total needs a basis (where the count came from)"
            raise DomainError(msg)
        object.__setattr__(self, "basis", basis)


@dataclass(frozen=True, slots=True)
class RegistrySnapshot:
    """A dated, frozen record of what a registry contained; part of the published dataset."""

    ecosystem: EcosystemId
    taken_at: datetime
    source: str
    name_count: int
    notes: tuple[str, ...] = field(default=())
    completeness: SnapshotCompleteness = SnapshotCompleteness.PARTIAL
    total: RegistryTotal | None = None

    def __post_init__(self) -> None:
        _require_aware(self.taken_at, "snapshot time")
        if self.name_count < 0:
            msg = "snapshot name count cannot be negative"
            raise DomainError(msg)

    @property
    def coverage_share(self) -> float | None:
        """Names in the snapshot over the registry's estimated total (capped at 1), if known."""
        if self.total is None:
            return None
        return min(1.0, self.name_count / self.total.count)
