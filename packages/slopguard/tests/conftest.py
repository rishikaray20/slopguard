"""Shared fixtures. HTTP is only ever served from recorded fixtures through respx."""

import random
from collections.abc import AsyncIterator

import httpx
import pytest
from sg_support import NOW, SETTINGS

from slopguard.adapters.http.fetcher import HttpFetcher, build_client
from slopguard.adapters.memory.fakes import FixedClock, InMemoryMetadataCache


async def _no_sleep(_: float) -> None:
    return None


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
