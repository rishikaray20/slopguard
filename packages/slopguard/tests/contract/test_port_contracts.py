"""Contract tests: every adapter of a port, fakes included, must behave the same (LSP)."""

import sqlite3
from collections.abc import Awaitable, Callable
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
from slopguard.domain.ecosystem import PyPIEcosystem
from slopguard.domain.names import PYPI, PackageName
from slopguard.domain.registry import Existence, PackageHistory, RegistrySnapshot, Release
from slopguard.ports.registry import KnownNames, NameExistence, ReleaseHistory
from slopguard.ports.storage import CachedEntry, MetadataCache

PY = PyPIEcosystem()
REAL = PY.name("idna")
GHOST = PY.name("slopguard-verify-nonexistent-zq9x")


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


def _sqlite_known() -> KnownNames:
    store = SqliteNameSnapshot(sqlite3.connect(":memory:"))
    store.replace(RegistrySnapshot(PYPI, NOW, "test", 1), [REAL], complete=True)
    return store


KNOWN: dict[str, Callable[[], KnownNames]] = {
    "in-memory": lambda: InMemoryKnownNames(frozenset({REAL}), frozenset({PYPI})),
    "sqlite": _sqlite_known,
}


@pytest.mark.parametrize("build", list(KNOWN.values()), ids=list(KNOWN))
def test_known_names_contract(build: Callable[[], KnownNames]) -> None:
    known = build()
    assert known.contains(REAL)
    assert not known.contains(GHOST)
    assert known.covers(PYPI)
    assert not known.contains(PackageName(REAL.ecosystem, "other"))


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
