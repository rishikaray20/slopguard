"""Fact sources (existence, history, malicious feed, popularity): the fake world or live."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from importlib.metadata import version

from slopbench.adapters.config.campaign_config import RegistryConfig
from slopbench.bootstrap.fake_world import build_fake_world
from slopguard.adapters.cache.sqlite_cache import connect
from slopguard.adapters.http.fetcher import HttpSettings
from slopguard.adapters.osv.feed import OsvMaliciousFeed
from slopguard.adapters.popularity.sources import SqlitePopularityStore
from slopguard.adapters.system.clock import SystemClock
from slopguard.bootstrap.registries import live_registries, user_agent
from slopguard.domain.ecosystem import EcosystemRegistry
from slopguard.ports.registry import (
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


@asynccontextmanager
async def open_fact_sources(
    registry: RegistryConfig, ecosystems: EcosystemRegistry
) -> AsyncIterator[FactSources]:
    if registry.mode == "fake":
        world = build_fake_world(ecosystems)
        yield FactSources(world.registry, world.registry, world.feed, world.popularity)
        return
    if not registry.contact_configured:
        msg = (
            "registry.contact must be a real address before querying live registries (DEFERRED D3)"
        )
        raise ValueError(msg)
    settings = HttpSettings(user_agent(version("slopguard"), registry.contact))
    clock = SystemClock()
    live = live_registries(registry.cache_path, settings, clock)
    osv_names = {e.id: e.osv_name for e in ecosystems}
    feed = OsvMaliciousFeed(live.fetcher, live.cache, clock, osv_names)
    popularity = SqlitePopularityStore(connect(registry.popularity_path)).load()
    router = live.router()
    try:
        yield FactSources(router, router, feed, popularity)
    finally:
        await live.aclose()
