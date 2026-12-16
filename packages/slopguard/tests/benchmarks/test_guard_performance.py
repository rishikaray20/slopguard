"""Section 5 performance gates, measured with the real adapters over recorded fixtures.

* a guard check of 50 dependencies with a warm cache has p95 < 50 ms;
* at most one network request per unique (ecosystem, name) per TTL.

The cold pass goes through the real HttpFetcher, CachedDocumentSource, SQLite cache and OSV
feed, with respx serving the recorded PyPI and OSV documents. Every timed warm pass builds a new
guard, as each CLI invocation would.
"""

import json
import statistics
import time
from pathlib import Path

import httpx
import pytest
import respx
from guard_world import PY
from sg_support import NOW, SETTINGS, load_fixture

from slopguard.adapters.cache.sqlite_cache import SqliteMetadataCache, connect
from slopguard.adapters.config.policy_yaml import load_policy
from slopguard.adapters.http.fetcher import HttpFetcher, LazyClient
from slopguard.adapters.http.records import CachedDocumentSource
from slopguard.adapters.memory.fakes import FixedClock, InMemoryLockfileHistory
from slopguard.adapters.osv.feed import QUERYBATCH_URL, OsvMaliciousFeed
from slopguard.adapters.popularity.similarity import RapidfuzzSimilarity
from slopguard.adapters.popularity.sources import InMemoryPopularity
from slopguard.adapters.pypi.registry import pypi_registry
from slopguard.bootstrap.guard import GuardSources, build_guard
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems
from slopguard.domain.package import PackageRef, Source
from slopguard.domain.registry import PopularityEntry
from slopguard.ports.guard import Mode

pytestmark = pytest.mark.benchmark_gate
DEPENDENCIES = 50
WARM_RUNS = 40
P95_BUDGET_MS = 50.0
ECOSYSTEMS = EcosystemRegistry(builtin_ecosystems())
REFS = [PackageRef(PY.name(f"dependency-{i}"), None, Source.MANIFEST) for i in range(DEPENDENCIES)]


def _osv_reply(request: httpx.Request) -> httpx.Response:
    queries = json.loads(request.content)["queries"]
    return httpx.Response(200, json={"results": [{} for _ in queries]})


async def _check(cache_path: Path) -> bool:
    """Run one guard check; return whether it had to open an HTTP client."""
    clock = FixedClock(NOW)
    client = LazyClient(SETTINGS)
    try:
        fetcher = HttpFetcher(client, SETTINGS)
        cache = SqliteMetadataCache(connect(cache_path))
        registry = pypi_registry(CachedDocumentSource(fetcher, cache, clock, "pypi"))
        feed = OsvMaliciousFeed(fetcher, cache, clock, {PY.id: "PyPI"})
        popular = [
            (PopularityEntry(PY.name(n), i + 1, 10**6), 7)
            for i, n in enumerate(("requests", "numpy"))
        ]
        index = InMemoryPopularity(popular)
        sources = GuardSources(
            registry,
            registry,
            feed,
            index,
            index,
            RapidfuzzSimilarity(index, [PY.id]),
            InMemoryLockfileHistory(),
        )
        guard = build_guard(sources, load_policy(None, ECOSYSTEMS), ECOSYSTEMS, clock)
        await guard.assess(REFS, Mode.RUNTIME)
        return client.is_started()
    finally:
        await client.aclose()


@respx.mock(assert_all_called=False)
async def test_warm_guard_check_of_50_dependencies(
    tmp_path: Path, respx_mock: respx.MockRouter
) -> None:
    document = load_fixture("pypi/json_idna.json")
    pypi = respx_mock.get(url__regex=r"https://pypi\.org/pypi/dependency-\d+/json").respond(
        json=document
    )
    osv = respx_mock.post(QUERYBATCH_URL).mock(side_effect=_osv_reply)
    cache_path = tmp_path / "cache.sqlite"
    await _check(cache_path)  # cold: fills the cache
    cold_requests = pypi.call_count
    assert cold_requests == DEPENDENCIES  # one document per unique name serves every signal
    timings = []
    for _ in range(WARM_RUNS):
        start = time.perf_counter()
        used_network = await _check(cache_path)
        timings.append((time.perf_counter() - start) * 1000)
        assert not used_network
    assert pypi.call_count == cold_requests  # warm runs never touch the network
    assert osv.call_count == 1
    p95 = statistics.quantiles(timings, n=20)[-1]
    report = {"p50_ms": statistics.median(timings), "p95_ms": p95, "runs": WARM_RUNS}
    (tmp_path / "guard_benchmark.json").write_text(json.dumps(report), encoding="utf-8")
    print(f"warm guard check, {DEPENDENCIES} deps: {report}")  # noqa: T201 - surfaced with -s
    assert p95 < P95_BUDGET_MS
