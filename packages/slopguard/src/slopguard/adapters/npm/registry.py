"""npm registry metadata (docs/verification/npm.md).

The full packument is needed: the abbreviated install document has no ``time`` object, so
package age would be unknowable. Scoped names are sent as ``@scope%2Fname``.
"""

from datetime import datetime

from pydantic import Field

from slopguard.adapters.http.history_codec import EdgeModel, encode_history, usable_version
from slopguard.adapters.http.records import CachedDocumentSource, DocumentRegistry
from slopguard.domain.names import NPM

DEFAULT_REGISTRY = "https://registry.npmjs.org"
_TIME_META_KEYS = frozenset({"created", "modified", "unpublished"})


class _Maintainer(EdgeModel):
    name: str = ""


class _Packument(EdgeModel):
    name: str
    time: dict[str, object] = Field(default_factory=dict)
    maintainers: list[_Maintainer] = Field(default_factory=list)


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo else None


def summarise_packument(document: object) -> dict[str, object]:
    packument = _Packument.model_validate(document)
    releases = [
        (version, moment)
        for version, raw in packument.time.items()
        if version not in _TIME_META_KEYS
        and usable_version(version)
        and (moment := _parse_time(raw))
    ]
    created = _parse_time(packument.time.get("created"))
    maintainers = len({m.name for m in packument.maintainers if m.name})
    return encode_history(releases, maintainers, created)


def npm_registry(
    source: CachedDocumentSource, base_url: str = DEFAULT_REGISTRY
) -> DocumentRegistry:
    base = base_url.rstrip("/")
    return DocumentRegistry(
        source,
        NPM,
        lambda name: f"{base}/{name.url_component()}",
        summarise_packument,
        {"Accept": "application/json"},
    )
