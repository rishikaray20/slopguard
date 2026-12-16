"""Compact, versioned JSON form of PackageHistory used in cache payloads and snapshots."""

from collections.abc import Mapping
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from slopguard.domain.names import PackageName
from slopguard.domain.registry import PackageHistory, Release
from slopguard.domain.text import has_unsafe_characters

FORMAT_VERSION = 1
MAX_VERSION_LENGTH = 128


class EdgeModel(BaseModel):
    """Base for registry payload models: unknown fields ignored, instances immutable."""

    model_config = ConfigDict(extra="ignore", frozen=True)


def usable_version(version: str) -> bool:
    """Return True for registry version strings that are safe to keep."""
    return 0 < len(version) <= MAX_VERSION_LENGTH and not has_unsafe_characters(version)


def encode_history(
    releases: list[tuple[str, datetime]], maintainers: int, created: datetime | None
) -> dict[str, object]:
    return {
        "v": FORMAT_VERSION,
        "releases": [[version, moment.isoformat()] for version, moment in sorted(releases)],
        "maintainers": maintainers,
        "created": created.isoformat() if created else None,
    }


def decode_history(name: PackageName, payload: Mapping[str, object]) -> PackageHistory:
    if payload.get("v") != FORMAT_VERSION:
        msg = "unsupported history payload version"
        raise ValueError(msg)
    raw_releases = payload.get("releases")
    maintainers = payload.get("maintainers")
    created = payload.get("created")
    if not isinstance(raw_releases, list) or not isinstance(maintainers, int):
        msg = "malformed history payload"
        raise TypeError(msg)
    releases = tuple(
        Release(datetime.fromisoformat(str(when)), str(version)) for version, when in raw_releases
    )
    created_at = datetime.fromisoformat(created) if isinstance(created, str) else None
    return PackageHistory(name, releases, maintainers, created_at)
