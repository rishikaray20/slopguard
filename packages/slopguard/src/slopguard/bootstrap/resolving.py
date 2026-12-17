"""Composition of resolver mode: one resolver per package manager (ADR 0008 amendment 2)."""

from pathlib import Path

from slopguard.adapters.resolvers.npm import NpmResolver
from slopguard.adapters.resolvers.pip import PipResolver
from slopguard.adapters.resolvers.process import SubprocessRunner
from slopguard.adapters.resolvers.uv import UvResolver
from slopguard.application.install import InstallResolution
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems
from slopguard.domain.names import NPM, PYPI


def install_resolution(project: Path) -> InstallResolution:
    """Build resolvers for pip, uv and npm; yarn and pnpm have none yet (parse-only, D20)."""
    ecosystems = EcosystemRegistry(builtin_ecosystems())
    runner = SubprocessRunner()
    pypi, npm = ecosystems.get(PYPI), ecosystems.get(NPM)
    return InstallResolution(
        [
            PipResolver(runner, pypi, project),
            UvResolver(runner, pypi, project),
            NpmResolver(runner, npm, project),
        ]
    )
