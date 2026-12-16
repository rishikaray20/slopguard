"""Composition of the live, cached registry adapters (shared by slopguard and slopbench)."""

from dataclasses import dataclass
from pathlib import Path

from slopguard.adapters.cache.sqlite_cache import SqliteMetadataCache, connect
from slopguard.adapters.http.fetcher import HttpFetcher, HttpSettings, LazyClient
from slopguard.adapters.http.records import CachedDocumentSource, CachePolicy, DocumentRegistry
from slopguard.adapters.npm.registry import npm_registry
from slopguard.adapters.pypi.registry import pypi_registry
from slopguard.application.routing import EcosystemRouter
from slopguard.domain.names import NPM, PYPI, EcosystemId
from slopguard.ports.storage import Clock


def user_agent(version: str, contact: str) -> str:
    """Section 2 rule 5: name the project and a contact address taken from config."""
    return f"slopguard/{version} (package-hallucination research and install guard; {contact})"


@dataclass(frozen=True, slots=True)
class LiveRegistries:
    client: LazyClient
    fetcher: HttpFetcher
    cache: SqliteMetadataCache
    by_ecosystem: dict[EcosystemId, DocumentRegistry]

    def router(self) -> EcosystemRouter:
        registries = dict(self.by_ecosystem)
        return EcosystemRouter(registries, registries)

    async def aclose(self) -> None:
        await self.client.aclose()


def live_registries(
    cache_path: Path,
    settings: HttpSettings,
    clock: Clock,
    policy: CachePolicy | None = None,
    *,
    offline: bool = False,
) -> LiveRegistries:
    client = LazyClient(settings, offline=offline)
    fetcher = HttpFetcher(client, settings)
    cache = SqliteMetadataCache(connect(cache_path))
    pypi = pypi_registry(CachedDocumentSource(fetcher, cache, clock, "pypi", policy))
    npm = npm_registry(CachedDocumentSource(fetcher, cache, clock, "npm", policy))
    return LiveRegistries(client, fetcher, cache, {PYPI: pypi, NPM: npm})
