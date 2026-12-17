"""Contract tests: every adapter of a port, fakes included, must behave the same (LSP)."""

import sqlite3
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from sg_support import NOW, SETTINGS, load_fixture

from slopguard.adapters.cache.sqlite_cache import SqliteMetadataCache
from slopguard.adapters.http.fetcher import HttpFetcher
from slopguard.adapters.http.records import CachedDocumentSource
from slopguard.adapters.memory.fakes import (
    FixedClock,
    InMemoryKnownNames,
    InMemoryMetadataCache,
    InMemoryRegistry,
)
from slopguard.adapters.pypi.registry import pypi_registry
from slopguard.adapters.snapshot.store import SqliteNameSnapshot
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.names import NPM, PYPI, EcosystemId, PackageName
from slopguard.domain.registry import (
    Existence,
    PackageHistory,
    RegistrySnapshot,
    Release,
    SnapshotCompleteness,
)
from slopguard.ports.registry import KnownNames, NameExistence, ReleaseHistory
from slopguard.ports.storage import CachedEntry, MetadataCache

PY = PyPIEcosystem()
REAL = PY.name("idna")
GHOST = PY.name("slopguard-verify-nonexistent-zq9x")
NPM_REAL = NpmEcosystem().name("left-pad")
NPM_GHOST = NpmEcosystem().name("zz-slopguard-probe-404")
INCOMPLETE = [c for c in SnapshotCompleteness if c is not SnapshotCompleteness.COMPLETE]


class RegistryUnderTest(NameExistence, ReleaseHistory):
    pass


def _fake_registry() -> NameExistence | ReleaseHistory:
    history = PackageHistory(REAL, (Release(datetime(2013, 7, 16, tzinfo=UTC), "0.2"),), 1)
    return InMemoryRegistry({REAL: history})


def _http_registry() -> NameExistence | ReleaseHistory:
    respx.get("https://pypi.org/pypi/idna/json").respond(
        200, json=load_fixture("pypi/json_idna.json")
    )
    respx.get(f"https://pypi.org/pypi/{GHOST.value}/json").respond(
        404, json={"message": "Not Found"}
    )
    fetcher = HttpFetcher(httpx.AsyncClient(), SETTINGS)
    return pypi_registry(
        CachedDocumentSource(fetcher, InMemoryMetadataCache(), FixedClock(NOW), "pypi")
    )


REGISTRIES: dict[str, Callable[[], NameExistence | ReleaseHistory]] = {
    "in-memory": _fake_registry,
    "pypi-http": _http_registry,
}


@pytest.fixture(params=sorted(REGISTRIES))
def registry(request: pytest.FixtureRequest) -> object:
    with respx.mock:
        yield REGISTRIES[request.param]()


async def _call(fn: Callable[[], Awaitable[object]]) -> object:
    with respx.mock(assert_all_called=False):
        return await fn()


async def test_registry_contract_existence(registry: RegistryUnderTest) -> None:
    assert await registry.exists(REAL) is Existence.EXISTS
    assert await registry.exists(GHOST) is Existence.NOT_FOUND


async def test_registry_contract_history(registry: RegistryUnderTest) -> None:
    history = await registry.history(REAL)
    assert history is not None
    assert history.name == REAL
    assert history.first_seen is not None
    assert history.first_seen.year == 2013
    assert await registry.history(GHOST) is None


def _sqlite_known(levels: Mapping[EcosystemId, SnapshotCompleteness]) -> KnownNames:
    store = SqliteNameSnapshot(sqlite3.connect(":memory:"))
    for ecosystem, level in levels.items():
        listed = [n for n in (REAL, NPM_REAL) if n.ecosystem == ecosystem]
        store.replace(RegistrySnapshot(ecosystem, NOW, "test", 1, completeness=level), listed)
    return store


def _memory_known(levels: Mapping[EcosystemId, SnapshotCompleteness]) -> KnownNames:
    return InMemoryKnownNames(frozenset({REAL, NPM_REAL}), dict(levels))


KNOWN: dict[str, Callable[[Mapping[EcosystemId, SnapshotCompleteness]], KnownNames]] = {
    "in-memory": _memory_known,
    "sqlite": _sqlite_known,
}


@pytest.mark.parametrize("build", list(KNOWN.values()), ids=list(KNOWN))
def test_known_names_contract(build: Callable[..., KnownNames]) -> None:
    known = build({PYPI: SnapshotCompleteness.COMPLETE})
    assert known.contains(REAL)
    assert not known.contains(GHOST)
    assert known.completeness(PYPI) is SnapshotCompleteness.COMPLETE
    assert known.completeness(NPM) is SnapshotCompleteness.PARTIAL  # no npm snapshot at all
    assert not known.contains(PackageName(REAL.ecosystem, "other"))
    assert known.existence(REAL) is Existence.EXISTS
    assert known.existence(GHOST) is Existence.NOT_FOUND  # a complete snapshot may deny


@pytest.mark.parametrize("level", INCOMPLETE)
@pytest.mark.parametrize("build", list(KNOWN.values()), ids=list(KNOWN))
def test_known_names_contract_incomplete_snapshot_never_denies(
    build: Callable[..., KnownNames], level: SnapshotCompleteness
) -> None:
    """ADR 0004 invariant: a partial or near-complete snapshot only ever confirms a name."""
    known = build({PYPI: level, NPM: level})
    assert known.completeness(NPM) is level
    assert known.existence(REAL) is Existence.EXISTS
    assert known.existence(NPM_REAL) is Existence.EXISTS
    for absent in (GHOST, NPM_GHOST, NpmEcosystem().name("@scope/absent")):
        assert known.existence(absent) is Existence.UNKNOWN


CACHES: dict[str, Callable[[], MetadataCache]] = {
    "in-memory": InMemoryMetadataCache,
    "sqlite": lambda: SqliteMetadataCache(sqlite3.connect(":memory:")),
}


@pytest.mark.parametrize("build", list(CACHES.values()), ids=list(CACHES))
def test_metadata_cache_contract(build: Callable[[], MetadataCache]) -> None:
    cache = build()
    entry = CachedEntry(
        "ns",
        "k",
        found=True,
        payload='{"a":1}',
        etag=None,
        fetched_at=NOW,
        expires_at=NOW + timedelta(hours=1),
    )
    assert cache.get("ns", "k") is None
    cache.put(entry)
    assert cache.get("ns", "k") == entry
    newer = CachedEntry(
        "ns", "k", found=False, payload="{}", etag='"x"', fetched_at=NOW, expires_at=NOW
    )
    cache.put(newer)
    assert cache.get("ns", "k") == newer
    assert cache.get("other", "k") is None
