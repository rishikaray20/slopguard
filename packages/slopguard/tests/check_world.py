"""A requirements file over the guard test world, for check, golden and CLI tests."""

import sqlite3
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

from guard_world import JS, guard_sources
from sg_support import NOW

from slopguard.adapters.config.policy_yaml import load_policy
from slopguard.adapters.memory.fakes import FixedClock
from slopguard.adapters.snapshot.store import SqliteNameSnapshot
from slopguard.application.check import CheckService, collect
from slopguard.bootstrap.guard import build_guard
from slopguard.bootstrap.parsing import manifest_parsers
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems
from slopguard.domain.names import NPM, PackageName
from slopguard.domain.policy import Policy
from slopguard.domain.registry import RegistrySnapshot, RegistryTotal
from slopguard.ports.report import CheckReport

ECOSYSTEMS = EcosystemRegistry(builtin_ecosystems())
PARSERS = manifest_parsers(ECOSYSTEMS)
REQUIREMENTS = """\
requests==2.32.3
numpy>=2
tiny-geo-parse
fresh-squat
evil-pkg
reqeusts-helper-made-up
mypkg @ https://example.invalid/mypkg-1.0.tar.gz
"""


def snapshot_catalog() -> SqliteNameSnapshot:
    """Build a partial npm snapshot with estimated coverage, shown in every report's provenance."""
    store = SqliteNameSnapshot(sqlite3.connect(":memory:"))
    total = RegistryTotal(4_738_442, "npm replicate /registry/ doc_count (update_seq 153279239)")
    seeds = [JS.name("express"), JS.name("react")]
    store.replace(RegistrySnapshot(NPM, NOW, "npm popularity seeds", 2, total=total), seeds)
    return store


def check_service(policy: Policy | None = None) -> CheckService:
    chosen = policy or load_policy(None, ECOSYSTEMS)
    guard = build_guard(guard_sources(), chosen, ECOSYSTEMS, FixedClock(NOW))
    return CheckService(guard, catalog=snapshot_catalog())


async def run_check(
    files: Mapping[str, str], baseline: frozenset[PackageName] | None = None
) -> CheckReport:
    collected = collect(files, PARSERS)
    return await check_service().check(
        collected.by_requirement, collected.issues, baseline, tuple(files)
    )


@asynccontextmanager
async def fake_open_check_service(*_: object) -> AsyncIterator[CheckService]:
    yield check_service()
