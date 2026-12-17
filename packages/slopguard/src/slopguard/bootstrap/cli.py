"""Composition root for the ``slopguard`` command line."""

import json
import os
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

from slopguard.adapters.cache.sqlite_cache import connect
from slopguard.adapters.config.policy_yaml import load_policy
from slopguard.adapters.http.fetcher import HttpFetcher, HttpSettings
from slopguard.adapters.manifests.python import RequirementsParser
from slopguard.adapters.npm.downloads import NpmDownloadStats
from slopguard.adapters.osv.feed import OsvMaliciousFeed
from slopguard.adapters.popularity.similarity import RapidfuzzSimilarity
from slopguard.adapters.popularity.sources import (
    TOP_PYPI_PERIOD_DAYS,
    SqlitePopularityStore,
    fetch_npm_popular,
    fetch_top_pypi,
)
from slopguard.adapters.snapshot.npm_total import fetch_npm_total
from slopguard.adapters.snapshot.store import SqliteNameSnapshot, fetch_pypi_names
from slopguard.adapters.system.clock import SystemClock
from slopguard.adapters.vcs.git import GitLockfileHistory, names_at, revision_exists
from slopguard.application.check import CheckService
from slopguard.application.routing import DownloadRouter
from slopguard.bootstrap.guard import GuardSources, build_guard
from slopguard.bootstrap.parsing import install_parsers, manifest_parsers
from slopguard.bootstrap.registries import LiveRegistries, live_registries, user_agent
from slopguard.domain.contact import checked_contact
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems
from slopguard.domain.names import NPM, PYPI, EcosystemId
from slopguard.domain.registry import RegistrySnapshot, RegistryTotal, SnapshotCompleteness
from slopguard.ports.parsing import InstallCommandParser, ManifestParser
from slopguard.ports.registry import SourceUnavailableError

NPM_SEED_QUERIES = (
    "keywords:framework", "keywords:cli", "keywords:react", "keywords:utility", "keywords:http",
    "keywords:test", "keywords:parser", "keywords:typescript", "keywords:database", "keywords:node",
)  # fmt: skip
NO_CONTACT = "offline; no contact needed"  # only ever used when nothing is sent
MISSING_CONTACT = (
    "set SLOPGUARD_CONTACT to an address registries can reach you at (it goes into the "
    "User-Agent, section 2 rule 5), or run with --offline"
)
NPM_WEEKLY_PERIOD_DAYS = 7  # npm search reports weekly downloads
PYPI_SOURCE = "pypi simple index"
NPM_SOURCE = "npm popularity seeds (registry search)"  # partial: ADR 0004


def data_dir() -> Path:
    configured = os.environ.get("SLOPGUARD_HOME")
    return Path(configured) if configured else Path.home() / ".cache" / "slopguard"


def contact() -> str | None:
    """Return the User-Agent contact address (section 2 rule 5) from ``SLOPGUARD_CONTACT``.

    Raises ValueError when it is set but is neither an e-mail address nor an https URL.
    """
    configured = os.environ.get("SLOPGUARD_CONTACT", "").strip()
    return checked_contact(configured) if configured else None


def _user_agent(*, offline: bool) -> str:
    """Live requests require a valid contact address; offline runs send nothing, need none."""
    if offline:
        return user_agent(version("slopguard"), NO_CONTACT)
    address = contact()
    if address is None:
        raise ValueError(MISSING_CONTACT)
    return user_agent(version("slopguard"), address)


@dataclass(frozen=True, slots=True)
class CliOptions:
    policy: Path | None = None
    offline: bool = False
    history_revision: str = "HEAD"


@dataclass(frozen=True, slots=True)
class Parsers:
    ecosystems: EcosystemRegistry
    manifests: Sequence[ManifestParser]
    commands: Sequence[InstallCommandParser]


def parsers() -> Parsers:
    ecosystems = EcosystemRegistry(builtin_ecosystems())
    return Parsers(ecosystems, manifest_parsers(ecosystems), install_parsers(ecosystems))


def constraints_parser() -> RequirementsParser:
    """pip/uv constraint files share the requirements-file syntax, whatever their name."""
    return RequirementsParser(EcosystemRegistry(builtin_ecosystems()).get(PYPI))


ALLOWED_UNKNOWN_LOG = "allowed-unknown-options.jsonl"


def record_allowed_unknown(tool: str, messages: Sequence[str]) -> Path:
    """Append one audit line per wrapped command whose unknown options the user allowed."""
    directory = data_dir()
    directory.mkdir(parents=True, exist_ok=True)
    line = {"at": SystemClock().now().isoformat(), "tool": tool, "options": list(messages)}
    target = directory / ALLOWED_UNKNOWN_LOG
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line) + "\n")
    return target


def _registries(offline: bool) -> LiveRegistries:  # noqa: FBT001 - internal helper
    agent = _user_agent(offline=offline)
    settings = HttpSettings(agent, max_retries=0) if offline else HttpSettings(agent)
    return live_registries(data_dir() / "registry.sqlite", settings, SystemClock(), offline=offline)


def _snapshot() -> SqliteNameSnapshot | None:
    path = data_dir() / "snapshot.sqlite"
    return SqliteNameSnapshot(connect(path)) if path.exists() else None


@asynccontextmanager
async def open_check_service(
    options: CliOptions, project_files: Sequence[str], repo: Path
) -> AsyncIterator[CheckService]:
    p = parsers()
    policy = load_policy(options.policy, p.ecosystems)
    live = _registries(options.offline)
    clock = SystemClock()
    popularity = SqlitePopularityStore(connect(data_dir() / "popularity.sqlite")).load()
    snapshot = _snapshot()
    sources = GuardSources(
        existence=live.router(),
        histories=live.router(),
        feed=OsvMaliciousFeed(
            live.fetcher, live.cache, clock, {e.id: e.osv_name for e in p.ecosystems}
        ),
        downloads=DownloadRouter(
            {NPM: NpmDownloadStats(live.fetcher, live.cache, clock), PYPI: popularity}
        ),
        popularity=popularity,
        similar=RapidfuzzSimilarity(popularity, [e.id for e in p.ecosystems]),
        lockfile=GitLockfileHistory(
            names_at(repo, options.history_revision, project_files, p.manifests)
            if revision_exists(repo, options.history_revision)
            else None
        ),
        known=snapshot,
    )
    try:
        guard = build_guard(sources, policy, p.ecosystems, clock)
        yield CheckService(guard, policy.resolver, snapshot)
    finally:
        await live.aclose()


async def refresh_popularity() -> dict[str, int]:
    """Download the popularity lists (network; uses the contact User-Agent)."""
    p, live = parsers(), _registries(offline=False)
    try:
        pypi = await fetch_top_pypi(live.fetcher, p.ecosystems.get(PYPI))
        npm = await fetch_npm_popular(live.fetcher, p.ecosystems.get(NPM), NPM_SEED_QUERIES)
    finally:
        await live.aclose()
    store = SqlitePopularityStore(connect(data_dir() / "popularity.sqlite"))
    store.replace(PYPI, pypi, TOP_PYPI_PERIOD_DAYS)
    store.replace(NPM, npm, NPM_WEEKLY_PERIOD_DAYS)
    return {"pypi": len(pypi), "npm": len(npm)}


def export_snapshot(ecosystem: str, directory: Path) -> Path:
    """Write the stored snapshot as a dated, reproducible name list (ADR 0004)."""
    store = SqliteNameSnapshot(connect(data_dir() / "snapshot.sqlite"))
    return store.export(EcosystemId(ecosystem), directory)


async def _npm_total(fetcher: HttpFetcher) -> RegistryTotal | None:
    """Read npm's own count (estimated coverage denominator); on failure coverage is unknown."""
    try:
        return await fetch_npm_total(fetcher)
    except SourceUnavailableError:
        return None


async def refresh_snapshot() -> dict[str, int]:
    """Store the PyPI name list (one request, complete) and the partial npm snapshot.

    The npm snapshot is the stored popularity seeds (run refresh-popularity first); npm's own
    document count is read in one more request as the estimated denominator of its coverage.
    """
    p, live = parsers(), _registries(offline=False)
    popular = SqlitePopularityStore(connect(data_dir() / "popularity.sqlite")).load()
    seeds = [entry.name for entry in popular.entries(NPM)]
    try:
        names = await fetch_pypi_names(live.fetcher, p.ecosystems.get(PYPI))
        total = await _npm_total(live.fetcher) if seeds else None
    finally:
        await live.aclose()
    now, store = SystemClock().now(), SqliteNameSnapshot(connect(data_dir() / "snapshot.sqlite"))
    complete = SnapshotCompleteness.COMPLETE
    store.replace(
        RegistrySnapshot(PYPI, now, PYPI_SOURCE, len(names), completeness=complete), names
    )
    if seeds:
        store.replace(RegistrySnapshot(NPM, now, NPM_SOURCE, len(seeds), total=total), seeds)
    return {"pypi": len(names), "npm": len(seeds)}
