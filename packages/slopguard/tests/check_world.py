"""A requirements file over the guard test world, for check, golden and CLI tests."""

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

from guard_world import guard_sources
from sg_support import NOW

from slopguard.adapters.config.policy_yaml import load_policy
from slopguard.adapters.memory.fakes import FixedClock
from slopguard.application.check import CheckService, collect
from slopguard.bootstrap.guard import build_guard
from slopguard.bootstrap.parsing import manifest_parsers
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems
from slopguard.domain.names import PackageName
from slopguard.domain.policy import Policy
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


def check_service(policy: Policy | None = None) -> CheckService:
    chosen = policy or load_policy(None, ECOSYSTEMS)
    guard = build_guard(guard_sources(), chosen, ECOSYSTEMS, FixedClock(NOW))
    return CheckService(guard)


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
