"""Fact sources (existence, history, malicious feed, popularity): the fake world or live."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from importlib.metadata import version

from slopbench.adapters.config.campaign_config import RegistryConfig
from slopbench.bootstrap.fake_world import build_fake_world
from slopguard.adapters.cache.sqlite_cache import connect
from slopguard.adapters.http.fetcher import HttpSettings
from slopguard.adapters.memory.fakes import InMemoryLockfileHistory
from slopguard.adapters.npm.downloads import NpmDownloadStats
from slopguard.adapters.osv.feed import OsvMaliciousFeed
from slopguard.adapters.popularity.similarity import RapidfuzzSimilarity
from slopguard.adapters.popularity.sources import SqlitePopularityStore
from slopguard.adapters.system.clock import SystemClock
from slopguard.application.routing import DownloadRouter
from slopguard.bootstrap.guard import GuardSources
from slopguard.bootstrap.registries import live_registries, user_agent
from slopguard.domain.contact import checked_contact
from slopguard.domain.ecosystem import EcosystemRegistry
from slopguard.domain.names import NPM, PYPI
from slopguard.ports.registry import (
    DownloadStats,
    MaliciousPackageFeed,
    NameExistence,
    PopularityIndex,
    ReleaseHistory,
)


@dataclass(frozen=True, slots=True)
class FactSources:
    existence: NameExistence
    histories: ReleaseHistory
    feed: MaliciousPackageFeed
    popularity: PopularityIndex
    downloads: DownloadStats


@asynccontextmanager
async def open_fact_sources(
    registry: RegistryConfig, ecosystems: EcosystemRegistry
) -> AsyncIterator[FactSources]:
    if registry.mode == "fake":
        world = build_fake_world(ecosystems)
        yield FactSources(
            world.registry, world.registry, world.feed, world.popularity, world.registry
        )
        return
    if not registry.contact_configured:
        msg = (
            "registry.contact must be a real address before querying live registries (DEFERRED D3)"
        )
        raise ValueError(msg)
    contact = checked_contact(registry.contact)  # the same rule as SLOPGUARD_CONTACT
    settings = HttpSettings(user_agent(version("slopguard"), contact))
    clock = SystemClock()
    live = live_registries(registry.cache_path, settings, clock)
    osv_names = {e.id: e.osv_name for e in ecosystems}
    feed = OsvMaliciousFeed(live.fetcher, live.cache, clock, osv_names)
    popularity = SqlitePopularityStore(connect(registry.popularity_path)).load()
    router = live.router()
    npm_downloads = NpmDownloadStats(live.fetcher, live.cache, clock)
    downloads = DownloadRouter({NPM: npm_downloads, PYPI: popularity})  # PyPI: top-list counts
    try:
        yield FactSources(router, router, feed, popularity, downloads)
    finally:
        await live.aclose()


def guard_sources(sources: FactSources, ecosystems: EcosystemRegistry) -> GuardSources:
    """Guard inputs for research evaluation.

    There is no project context, so lockfile history is *unavailable* (left out of the score)
    rather than "new to this project" for every name, which would add a constant.
    """
    similar = RapidfuzzSimilarity(sources.popularity, [e.id for e in ecosystems])
    return GuardSources(
        existence=sources.existence,
        histories=sources.histories,
        feed=sources.feed,
        downloads=sources.downloads,
        popularity=sources.popularity,
        similar=similar,
        lockfile=InMemoryLockfileHistory(),
    )
