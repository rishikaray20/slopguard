from datetime import UTC, datetime, timedelta

import pytest
import respx
from sg_support import load_fixture

from slopguard.adapters.http.fetcher import HttpFetcher
from slopguard.adapters.http.history_codec import decode_history, encode_history
from slopguard.adapters.http.records import CachedDocumentSource, CachePolicy
from slopguard.adapters.memory.fakes import FixedClock, InMemoryMetadataCache
from slopguard.adapters.npm.registry import npm_registry, summarise_packument
from slopguard.adapters.pypi.registry import pypi_registry, summarise_project
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.names import PYPI, PackageName
from slopguard.domain.registry import Existence
from slopguard.ports.registry import SourceUnavailableError

IDNA = PyPIEcosystem().name("idna")
LEFT_PAD = NpmEcosystem().name("left-pad")
PYPI_URL = "https://pypi.org/pypi/idna/json"


def test_pypi_summary_uses_earliest_upload_and_owner_roles() -> None:
    summary = summarise_project(load_fixture("pypi/json_idna.json"))
    history = decode_history(IDNA, summary)
    assert history.first_seen == datetime(2013, 7, 16, 19, 29, 45, 445020, tzinfo=UTC)
    assert history.maintainer_count == 1
    assert "0.1" not in {r.version for r in history.releases}  # empty file list


def test_pypi_summary_falls_back_to_latest_files_without_releases_key() -> None:
    doc = load_fixture("pypi/json_idna.json")
    assert isinstance(doc, dict)
    doc.pop("releases")
    history = decode_history(IDNA, summarise_project(doc))
    assert history.release_count == 1


def test_npm_summary_reads_time_and_maintainers() -> None:
    history = decode_history(
        LEFT_PAD, summarise_packument(load_fixture("npm/packument_full_left-pad.json"))
    )
    assert history.created_at == datetime(2014, 3, 14, 9, 9, 20, 762000, tzinfo=UTC)
    assert history.release_count >= 1
    assert history.maintainer_count >= 1


def test_npm_summary_skips_hostile_versions_and_bad_times() -> None:
    doc = {
        "name": "x",
        "time": {"1.0.0\x1b[2J": "2020-01-01T00:00:00Z", "2.0.0": "nope", "3.0.0": 5},
    }
    assert decode_history(LEFT_PAD, summarise_packument(doc)).release_count == 0


def test_history_codec_rejects_bad_payloads() -> None:
    with pytest.raises(ValueError, match="version"):
        decode_history(IDNA, {"v": 99})
    with pytest.raises(TypeError):
        decode_history(IDNA, {"v": 1, "releases": "x", "maintainers": 1})
    payload = encode_history([], 0, datetime(2020, 1, 1, tzinfo=UTC))
    assert decode_history(IDNA, payload).created_at is not None


def _source(
    fetcher: HttpFetcher, cache: InMemoryMetadataCache, clock: FixedClock
) -> CachedDocumentSource:
    return CachedDocumentSource(fetcher, cache, clock, "pypi", CachePolicy())


@respx.mock
async def test_pypi_one_request_per_name_per_ttl(
    fetcher: HttpFetcher, cache: InMemoryMetadataCache, clock: FixedClock
) -> None:
    route = respx.get(PYPI_URL).respond(
        200, json=load_fixture("pypi/json_idna.json"), headers={"ETag": '"v1"'}
    )
    registry = pypi_registry(_source(fetcher, cache, clock))
    assert await registry.exists(IDNA) is Existence.EXISTS
    assert (await registry.history(IDNA)) is not None
    assert route.call_count == 1


@respx.mock
async def test_stale_entries_revalidate_with_etag(
    fetcher: HttpFetcher, cache: InMemoryMetadataCache, clock: FixedClock
) -> None:
    route = respx.get(PYPI_URL).respond(
        200, json=load_fixture("pypi/json_idna.json"), headers={"ETag": '"v1"'}
    )
    registry = pypi_registry(_source(fetcher, cache, clock))
    await registry.exists(IDNA)
    clock.moment += timedelta(days=2)
    route.respond(304)
    assert await registry.exists(IDNA) is Existence.EXISTS
    assert route.calls.last.request.headers["If-None-Match"] == '"v1"'
    assert cache.get("pypi", "idna").expires_at > clock.moment  # type: ignore[union-attr]


@respx.mock
async def test_not_found_is_cached_with_short_ttl(
    fetcher: HttpFetcher, cache: InMemoryMetadataCache, clock: FixedClock
) -> None:
    ghost = PackageName(PYPI, "slopguard-verify-nonexistent-zq9x")
    route = respx.get(f"https://pypi.org/pypi/{ghost.value}/json").respond(
        404, json={"message": "Not Found"}
    )
    registry = pypi_registry(_source(fetcher, cache, clock))
    assert await registry.exists(ghost) is Existence.NOT_FOUND
    assert await registry.history(ghost) is None
    assert route.call_count == 1
    entry = cache.get("pypi", ghost.value)
    assert entry is not None
    assert entry.expires_at - entry.fetched_at == CachePolicy().negative_ttl


@respx.mock
async def test_errors_become_unknown_existence(
    fetcher: HttpFetcher, cache: InMemoryMetadataCache, clock: FixedClock
) -> None:
    respx.get(PYPI_URL).respond(403)
    registry = pypi_registry(_source(fetcher, cache, clock))
    assert await registry.exists(IDNA) is Existence.UNKNOWN
    with pytest.raises(SourceUnavailableError):
        await registry.history(IDNA)


@respx.mock
async def test_malformed_documents_are_unavailable(
    fetcher: HttpFetcher, cache: InMemoryMetadataCache, clock: FixedClock
) -> None:
    respx.get(PYPI_URL).respond(200, json={"unexpected": True})
    with pytest.raises(SourceUnavailableError, match="unexpected"):
        await pypi_registry(_source(fetcher, cache, clock)).history(IDNA)


@respx.mock
async def test_npm_scoped_names_are_encoded(
    fetcher: HttpFetcher, cache: InMemoryMetadataCache, clock: FixedClock
) -> None:
    scoped = NpmEcosystem().name("@sindresorhus/is")
    route = respx.get("https://registry.npmjs.org/@sindresorhus%2Fis").respond(
        200, json=load_fixture("npm/packument_full_scoped.json")
    )
    registry = npm_registry(CachedDocumentSource(fetcher, cache, clock, "npm"))
    assert await registry.exists(scoped) is Existence.EXISTS
    assert route.calls.last.request.headers["Accept"] == "application/json"


async def test_registry_rejects_names_from_other_ecosystems(
    fetcher: HttpFetcher, cache: InMemoryMetadataCache, clock: FixedClock
) -> None:
    registry = npm_registry(CachedDocumentSource(fetcher, cache, clock, "npm"))
    assert await registry.exists(IDNA) is Existence.UNKNOWN
