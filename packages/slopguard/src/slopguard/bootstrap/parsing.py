"""Explicit registries of parsers (adding a format adds one line here, nothing else changes)."""

from slopguard.adapters.commands.npm_command import NpmCommandParser
from slopguard.adapters.commands.pip_command import PipCommandParser
from slopguard.adapters.manifests.javascript import (
    PackageJsonParser,
    PackageLockParser,
    PnpmLockParser,
    YarnLockParser,
)
from slopguard.adapters.manifests.python import (
    PyprojectParser,
    PythonLockParser,
    RequirementsParser,
)
from slopguard.domain.ecosystem import EcosystemRegistry
from slopguard.domain.names import NPM, PYPI
from slopguard.ports.parsing import InstallCommandParser, ManifestParser


def install_parsers(ecosystems: EcosystemRegistry) -> tuple[InstallCommandParser, ...]:
    pypi, npm = ecosystems.get(PYPI), ecosystems.get(NPM)
    return (PipCommandParser(pypi), NpmCommandParser(npm, pypi))


def manifest_parsers(ecosystems: EcosystemRegistry) -> tuple[ManifestParser, ...]:
    pypi, npm = ecosystems.get(PYPI), ecosystems.get(NPM)
    return (
        RequirementsParser(pypi),
        PyprojectParser(pypi),
        PythonLockParser(pypi),
        PackageJsonParser(npm, pypi),
        PackageLockParser(npm, pypi),
        PnpmLockParser(npm, pypi),
        YarnLockParser(npm, pypi),
    )
