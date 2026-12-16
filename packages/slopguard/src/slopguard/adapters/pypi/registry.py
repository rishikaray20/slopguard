"""PyPI metadata (docs/verification/pypi.md).

One request per name per TTL: ``GET https://pypi.org/pypi/<normalised>/json`` answers both
existence and release history. Release times come from ``releases[*][*].upload_time_iso_8601``
(the key order is not chronological, so the earliest upload is computed). ``releases`` is
deprecated upstream; if it disappears, the latest-release ``urls`` list is used instead and
the history is marked partial by having a single release (ADR 0004).
"""

from datetime import datetime

from pydantic import Field

from slopguard.adapters.http.history_codec import EdgeModel, encode_history, usable_version
from slopguard.adapters.http.records import CachedDocumentSource, DocumentRegistry
from slopguard.domain.names import PYPI

DEFAULT_BASE = "https://pypi.org"


class _File(EdgeModel):
    upload_time_iso_8601: datetime | None = None


class _Role(EdgeModel):
    user: str = ""


class _Ownership(EdgeModel):
    roles: list[_Role] = Field(default_factory=list)


class _Info(EdgeModel):
    name: str
    version: str = ""


class _Project(EdgeModel):
    info: _Info
    releases: dict[str, list[_File]] | None = None
    urls: list[_File] = Field(default_factory=list)
    ownership: _Ownership | None = None


def _upload_times(files: list[_File]) -> list[datetime]:
    return [f.upload_time_iso_8601 for f in files if f.upload_time_iso_8601]


def _releases(project: _Project) -> list[tuple[str, datetime]]:
    files_by_version = project.releases or {project.info.version: project.urls}
    return [
        (version, min(times))
        for version, files in files_by_version.items()
        if usable_version(version) and (times := _upload_times(files))
    ]


def _maintainer_count(project: _Project) -> int:
    roles = project.ownership.roles if project.ownership else []
    return len({role.user for role in roles if role.user})


def summarise_project(document: object) -> dict[str, object]:
    project = _Project.model_validate(document)
    releases = _releases(project)
    maintainers = _maintainer_count(project)
    return encode_history(releases, maintainers, created=None)


def pypi_registry(source: CachedDocumentSource, base_url: str = DEFAULT_BASE) -> DocumentRegistry:
    base = base_url.rstrip("/")
    return DocumentRegistry(
        source, PYPI, lambda name: f"{base}/pypi/{name.url_component()}/json", summarise_project
    )
