"""Builds the slopguard in-memory adapters from the fake world (adapters/fakes/world.py)."""

from dataclasses import dataclass
from datetime import timedelta

from slopbench.adapters.fakes.world import FakePackage, fake_packages
from slopguard.adapters.memory.fakes import InMemoryMaliciousFeed, InMemoryRegistry
from slopguard.adapters.popularity.sources import InMemoryPopularity
from slopguard.domain.ecosystem import EcosystemRegistry
from slopguard.domain.names import NPM, PYPI, PackageName
from slopguard.domain.registry import MaliciousRecord, PackageHistory, PopularityEntry, Release

LANGUAGE_ECOSYSTEM = {"python": PYPI, "javascript": NPM}
POPULAR_DOWNLOADS = 100_000


@dataclass(frozen=True, slots=True)
class FakeWorld:
    registry: InMemoryRegistry
    feed: InMemoryMaliciousFeed
    popularity: InMemoryPopularity


def _history(name: PackageName, package: FakePackage) -> PackageHistory:
    releases = tuple(
        Release(package.created + timedelta(days=30 * i), f"1.{i}.0")
        for i in range(package.releases)
    )
    return PackageHistory(name, releases, package.maintainers, package.created)


def build_fake_world(ecosystems: EcosystemRegistry) -> FakeWorld:
    histories: dict[PackageName, PackageHistory] = {}
    downloads: dict[PackageName, int] = {}
    records: dict[PackageName, tuple[MaliciousRecord, ...]] = {}
    popular: list[tuple[PopularityEntry, int]] = []
    for package in fake_packages():
        name = ecosystems.get(LANGUAGE_ECOSYSTEM[package.language]).name(package.name)
        histories[name] = _history(name, package)
        downloads[name] = package.weekly_downloads
        if package.malicious:
            records[name] = (MaliciousRecord(f"MAL-FAKE-{len(records) + 1:04d}", name, "fake"),)
        if package.weekly_downloads >= POPULAR_DOWNLOADS:
            rank = 1 + sum(1 for e, _ in popular if e.name.ecosystem == name.ecosystem)
            popular.append((PopularityEntry(name, rank, package.weekly_downloads), 7))
    return FakeWorld(
        InMemoryRegistry(histories, downloads),
        InMemoryMaliciousFeed(records),
        InMemoryPopularity(popular),
    )
