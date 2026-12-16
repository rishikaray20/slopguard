"""Storage and system ports."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class CachedEntry:
    """A cached, already-summarised registry answer (never raw untrusted bytes)."""

    namespace: str
    key: str
    found: bool
    payload: str  # compact JSON produced by the adapter that owns the namespace
    etag: str | None
    fetched_at: datetime
    expires_at: datetime

    def is_fresh(self, now: datetime) -> bool:
        return now < self.expires_at


class MetadataCache(Protocol):
    def get(self, namespace: str, key: str) -> CachedEntry | None:
        """Return the entry even if stale, so callers can revalidate with its ETag."""
        ...

    def put(self, entry: CachedEntry) -> None: ...


class Clock(Protocol):
    def now(self) -> datetime:
        """Return the current time, timezone-aware (UTC)."""
        ...
