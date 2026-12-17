import json
import sqlite3
from pathlib import Path

import pytest
import respx
from sg_support import load_fixture

from slopguard.adapters.cache.sqlite_cache import SqliteMetadataCache, connect
from slopguard.adapters.http.fetcher import HttpFetcher
from slopguard.adapters.memory.fakes import FixedClock, InMemoryMetadataCache
from slopguard.adapters.npm.downloads import NpmDownloadStats
from slopguard.adapters.osv.feed import QUERYBATCH_URL, OsvMaliciousFeed
from slopguard.adapters.popularity.similarity import RapidfuzzSimilarity
from slopguard.adapters.popularity.sources import (
    InMemoryPopularity,
    SqlitePopularityStore,
    fetch_npm_popular,
    fetch_top_pypi,
    parse_top_pypi,
)
from slopguard.adapters.snapshot.store import SqliteNameSnapshot, fetch_pypi_names
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.names import NPM, PYPI
from slopguard.domain.registry import RegistrySnapshot, SnapshotCompleteness
from slopguard.ports.registry import SourceUnavailableError
from slopguard.ports.storage import CachedEntry

PY, JS = PyPIEcosystem(), NpmEcosystem()
OSV_NAMES = {PYPI: "PyPI", NPM: "npm"}
COMPLETE = SnapshotCompleteness.COMPLETE


@respx.mock
async def test_osv_keeps_only_malicious_ids_and_caches(
    fetcher: HttpFetcher, cache: InMemoryMetadataCache, clock: FixedClock
) -> None:
    route = respx.post(QUERYBATCH_URL).respond(
        200, json=load_fixture("osv/querybatch_response.json")
    )
    feed = OsvMaliciousFeed(fetcher, cache, clock, OSV_NAMES)
    names = [PY.name("0requests"), JS.name("000webhost-api"), PY.name("idna")]
    found = await feed.lookup(names)
    assert {n.value for n in found} == {"0requests", "000webhost-api"}
    assert all(r.advisory_id.startswith("MAL-") for records in found.values() for r in records)
    sent = json.loads(route.calls.last.request.content)
    assert sent == load_fixture("osv/querybatch_request.json")
    await feed.lookup(names)
    assert route.call_count == 1


@respx.mock
async def test_osv_rejects_mismatched_or_failed_batches(
    fetcher: HttpFetcher, cache: InMemoryMetadataCache, clock: FixedClock
) -> None:
    feed = OsvMaliciousFeed(fetcher, cache, clock, OSV_NAMES)
    respx.post(QUERYBATCH_URL).respond(200, json={"results": []})
    with pytest.raises(SourceUnavailableError):
        await feed.lookup([PY.name("a")])
    respx.post(QUERYBATCH_URL).respond(400, json={})
    with pytest.raises(SourceUnavailableError):
        await feed.lookup([PY.name("b")])


@respx.mock
async def test_npm_downloads_bulk_scoped_and_unknown(
    fetcher: HttpFetcher, cache: InMemoryMetadataCache, clock: FixedClock
) -> None:
    base = "https://api.npmjs.org/downloads/point/last-week"
    body = load_fixture("npm/downloads_bulk.json")
    assert isinstance(body, dict)
    bulk = respx.get(f"{base}/left-pad,react,lodash,ghost-pkg").respond(
        200, json={**body, "ghost-pkg": None}
    )
    respx.get(f"{base}/@sindresorhus%2Fis").respond(
        200, json={"downloads": 9, "package": "@sindresorhus/is"}
    )
    respx.get(f"{base}/@x%2Fghost").respond(404, json={"error": "not found"})
    stats = NpmDownloadStats(fetcher, cache, clock)
    names = [JS.name(n) for n in ("left-pad", "react", "lodash")]
    ghosts = [JS.name("ghost-pkg"), JS.name("@x/ghost")]
    result = await stats.downloads([*names, JS.name("@sindresorhus/is"), *ghosts])
    assert {n.value for n in result} == {"left-pad", "react", "lodash", "@sindresorhus/is"}
    assert result[JS.name("@sindresorhus/is")].count == 9
    await stats.downloads([*names, *ghosts])
    assert bulk.call_count == 1


@respx.mock
async def test_npm_downloads_errors(
    fetcher: HttpFetcher, cache: InMemoryMetadataCache, clock: FixedClock
) -> None:
    respx.get("https://api.npmjs.org/downloads/point/last-week/a,b").respond(500)
    with pytest.raises(SourceUnavailableError):
        await NpmDownloadStats(fetcher, cache, clock).downloads([JS.name("a"), JS.name("b")])


@respx.mock
async def test_snapshot_refresh_and_export(
    fetcher: HttpFetcher, clock: FixedClock, tmp_path: Path
) -> None:
    respx.get("https://pypi.org/simple/").respond(
        200, json=load_fixture("pypi/simple_index_head.json")
    )
    names = await fetch_pypi_names(fetcher, PY)
    snapshot = SqliteNameSnapshot(sqlite3.connect(":memory:"))
    snapshot.replace(
        RegistrySnapshot(PYPI, clock.now(), "pypi-simple", len(names), completeness=COMPLETE),
        names,
    )
    assert snapshot.completeness(PYPI) is COMPLETE
    assert snapshot.completeness(NPM) is SnapshotCompleteness.PARTIAL
    assert snapshot.contains(names[0])
    assert snapshot.contains(names[-1])
    assert not snapshot.contains(PY.name("definitely-not-in-head"))
    exported = snapshot.export(PYPI, tmp_path)
    manifest = json.loads(exported.with_name(exported.name.replace(".txt.gz", ".json")).read_text())
    assert manifest["complete"] is True
    assert manifest["count"] == len(set(names))
    with pytest.raises(SourceUnavailableError):
        snapshot.export(NPM, tmp_path)


@respx.mock
async def test_snapshot_fetch_errors(fetcher: HttpFetcher) -> None:
    respx.get("https://pypi.org/simple/").respond(503)
    with pytest.raises(SourceUnavailableError):
        await fetch_pypi_names(fetcher, PY)


@respx.mock
async def test_popularity_sources_and_store(fetcher: HttpFetcher) -> None:
    respx.get(url__startswith="https://hugovk.dev/").respond(
        200, json=load_fixture("popularity/top_pypi_head.json")
    )
    search = respx.get(url__startswith="https://registry.npmjs.org/-/v1/search").respond(
        200, json=load_fixture("npm/search_sample.json")
    )
    top = await fetch_top_pypi(fetcher, PY)
    npm = await fetch_npm_popular(fetcher, JS, ["keywords:framework"], pages=2)
    assert all("popularity" not in str(c.request.url) for c in search.calls)  # NS-pop: no effect
    assert top[0].rank == 1
    assert top[0].downloads >= top[-1].downloads
    store = SqlitePopularityStore(sqlite3.connect(":memory:"))
    store.replace(PYPI, top, 30)
    store.replace(NPM, npm, 7)
    index = store.load()
    assert index.rank(top[0].name) == 1
    assert len(index.entries(NPM)) == len(npm)
    counts = await index.downloads([top[0].name, PY.name("not-popular-x")])
    assert list(counts) == [top[0].name]
    respx.get(url__startswith="https://hugovk.dev/").respond(500)
    with pytest.raises(SourceUnavailableError):
        await fetch_top_pypi(fetcher, PY)


def test_similarity_finds_typosquats_of_popular_names() -> None:
    entries = parse_top_pypi(
        {
            "rows": [
                {"project": "requests", "download_count": 10},
                {"project": "numpy", "download_count": 5},
            ]
        },
        PY,
    )
    index = InMemoryPopularity((e, 30) for e in entries)
    similar = RapidfuzzSimilarity(index, [PYPI, NPM])
    hits = similar.nearest(PY.name("reqeusts"))
    assert hits[0].name.value == "requests"
    assert hits[0].similarity > 0.7
    assert similar.nearest(PY.name("requests")) == []
    assert similar.nearest(PY.name("completely-unrelated-name")) == []
    assert similar.nearest(JS.name("requests")) == []


def test_sqlite_cache_round_trip(tmp_path: Path, clock: FixedClock) -> None:
    db = SqliteMetadataCache(connect(tmp_path / "sub" / "cache.sqlite"))
    assert db.get("ns", "k") is None
    entry = CachedEntry(
        "ns",
        "k",
        found=True,
        payload="{}",
        etag='"e"',
        fetched_at=clock.now(),
        expires_at=clock.now(),
    )
    db.put(entry)
    assert db.get("ns", "k") == entry
