"""Shared fixtures. HTTP is only ever served from recorded fixtures through respx."""

import random
from collections.abc import AsyncIterator

import httpx
import pytest
from sg_support import NOW, SETTINGS

from slopguard.adapters.http.fetcher import HttpFetcher, build_client
from slopguard.adapters.memory.fakes import FixedClock, InMemoryMetadataCache
from slopguard.application.install import InstallResolution
from slopguard.bootstrap import resolving
from slopguard.ports.parsing import ParseIssue


async def _no_sleep(_: float) -> None:
    return None


@pytest.fixture(autouse=True)
def _no_real_resolvers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never run a real package manager from the tests; resolver tests inject fakes."""
    monkeypatch.setattr(resolving, "install_resolution", lambda _project: InstallResolution([]))


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def cache() -> InMemoryMetadataCache:
    return InMemoryMetadataCache()


@pytest.fixture
async def http_client() -> AsyncIterator[httpx.AsyncClient]:
    client = build_client(SETTINGS)
    yield client
    await client.aclose()


@pytest.fixture
def fetcher(http_client: httpx.AsyncClient) -> HttpFetcher:
    return HttpFetcher(http_client, SETTINGS, sleep=_no_sleep, rng=random.Random(0))


@pytest.fixture(autouse=True)
def _no_ambient_index_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Keep the developer's own pip/uv/npm config and environment out of the wrapper tests."""
    from slopguard.adapters.commands import index_config  # noqa: PLC0415

    real, home = index_config.index_overrides, tmp_path_factory.mktemp("home")

    def hermetic(tool: str) -> tuple[ParseIssue, ...]:
        return real(tool, env={}, home=home)

    monkeypatch.setattr(index_config, "index_overrides", hermetic)
