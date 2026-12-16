"""A small in-memory world for guard tests and benchmarks."""

from datetime import datetime, timedelta

from sg_support import NOW

from slopguard.adapters.memory.fakes import (
    InMemoryLockfileHistory,
    InMemoryMaliciousFeed,
    InMemoryRegistry,
)
from slopguard.adapters.popularity.similarity import RapidfuzzSimilarity
from slopguard.adapters.popularity.sources import InMemoryPopularity
from slopguard.bootstrap.guard import GuardSources
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.names import PackageName
from slopguard.domain.registry import MaliciousRecord, PackageHistory, PopularityEntry, Release

PY, JS = PyPIEcosystem(), NpmEcosystem()
POPULAR = (PY.name("requests"), PY.name("numpy"), PY.name("flask"), JS.name("express"))
TAIL = PY.name("tiny-geo-parse")
FRESH = PY.name("fresh-squat")
BAD = PY.name("evil-pkg")
SEEN = PY.name("numpy")


def history(name: PackageName, start: datetime, releases: int, maintainers: int) -> PackageHistory:
    items = tuple(Release(start + timedelta(days=i), f"1.{i}") for i in range(releases))
    return PackageHistory(name, items, maintainers, start)


def world_registry(*, offline: bool = False, extra: int = 0) -> InMemoryRegistry:
    """Registry with the named packages plus ``extra`` old, healthy filler packages."""
    old = NOW - timedelta(days=3000)
    histories = {n: history(n, old, 50, 5) for n in POPULAR}
    histories[TAIL] = history(TAIL, NOW - timedelta(days=900), 6, 1)
    histories[FRESH] = history(FRESH, NOW - timedelta(days=3), 1, 1)
    histories[BAD] = history(BAD, NOW - timedelta(days=3), 1, 1)
    downloads = dict.fromkeys(POPULAR, 5_000_000) | {TAIL: 800, FRESH: 2, BAD: 10}
    for i in range(extra):
        name = PY.name(f"filler-package-{i}")
        histories[name] = history(name, old, 20, 3)
        downloads[name] = 50_000
    return InMemoryRegistry(histories, downloads, offline=offline)


def guard_sources(registry: InMemoryRegistry | None = None) -> GuardSources:
    registry = registry or world_registry()
    entries = [(PopularityEntry(n, i + 1, 5_000_000), 7) for i, n in enumerate(POPULAR)]
    index = InMemoryPopularity(entries)
    return GuardSources(
        existence=registry,
        histories=registry,
        feed=InMemoryMaliciousFeed({BAD: (MaliciousRecord("MAL-2026-1", BAD),)}),
        downloads=registry,
        popularity=index,
        similar=RapidfuzzSimilarity(index, [PY.id, JS.id]),
        lockfile=InMemoryLockfileHistory(frozenset({SEEN})),
    )
