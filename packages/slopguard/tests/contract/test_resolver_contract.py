"""Contract: every DependencyResolver behaves the same at its edges (LSP), whatever the tool says.

A resolver never raises for tool, network or output failures; it either resolves (pinned
packages, anything unsettled listed as unresolved) or skips with a notice. Garbage output never
comes back as a clean, empty resolution.
"""

import os
from collections.abc import Callable
from pathlib import Path

import pytest
from resolver_support import FakeRunner, failed, ok

from slopguard.adapters.resolvers.npm import NpmResolver
from slopguard.adapters.resolvers.pip import PipResolver
from slopguard.adapters.resolvers.uv import UvResolver
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.package import PackageRef, Source, VersionSpec
from slopguard.ports.parsing import InstallRequest
from slopguard.ports.resolving import (
    DependencyResolver,
    ProcessResult,
    ResolutionStatus,
)

PY, JS = PyPIEcosystem(), NpmEcosystem()


def programs(root: Path) -> dict[str, str]:
    """Tool paths; npm's own npm-cli.js exists so Windows does not skip as "not on PATH"."""
    cli = root / "nodejs" / "node_modules" / "npm" / "bin" / "npm-cli.js"
    cli.parent.mkdir(parents=True)
    cli.write_text("// never run", encoding="utf-8")
    npm = root / "nodejs" / ("npm.cmd" if os.name == "nt" else "npm")
    return {"pip": "/bin/pip", "uv": "/bin/uv", "npm": str(npm), "node": "/bin/node"}


NPM_CONFIG = ok('{"registry": "https://registry.npmjs.org/"}')

type Build = Callable[[FakeRunner, Path], tuple[DependencyResolver, InstallRequest]]


def _python(tool: str, resolver: type[PipResolver] | type[UvResolver]) -> Build:
    def build(runner: FakeRunner, _: Path) -> tuple[DependencyResolver, InstallRequest]:
        ref = PackageRef(PY.name("idna"), None, Source.INSTALL_COMMAND)
        return resolver(runner, PY), InstallRequest(tool, PY.id, (ref,), (), ())

    return build


def _npm(runner: FakeRunner, project: Path) -> tuple[DependencyResolver, InstallRequest]:
    ref = PackageRef(JS.name("ms"), None, Source.INSTALL_COMMAND)
    return NpmResolver(runner, JS, project), InstallRequest("npm", JS.id, (ref,), (), ())


BUILDS = {"pip": _python("pip", PipResolver), "uv": _python("uv", UvResolver), "npm": _npm}
PREAMBLE = {"pip": [ok()], "uv": [], "npm": [NPM_CONFIG]}  # configuration probes first
GARBAGE = [
    ok("\x1b[31m not what was expected \x00"),
    failed("segfault"),
    ProcessResult(0, "{}", "", truncated=True),
]


@pytest.mark.parametrize("tool", list(BUILDS))
@pytest.mark.parametrize("reply", GARBAGE, ids=["noise", "crash", "truncated"])
def test_garbage_is_never_a_clean_resolution(
    tool: str, reply: ProcessResult, tmp_path: Path
) -> None:
    runner = FakeRunner([*PREAMBLE[tool], reply], programs(tmp_path))
    resolver, request = BUILDS[tool](runner, tmp_path)
    resolution = resolver.resolve(request, request.requirements)
    assert resolution.packages == ()
    assert resolution.unresolved or resolution.status is ResolutionStatus.SKIPPED
    assert request.tool in resolver.tools
    assert len(runner.calls) == len(PREAMBLE[tool]) + 1  # the tool really was asked


@pytest.mark.parametrize("tool", list(BUILDS))
def test_a_missing_tool_skips_with_a_notice(tool: str, tmp_path: Path) -> None:
    resolver, request = BUILDS[tool](FakeRunner([]), tmp_path)
    resolution = resolver.resolve(request, request.requirements)
    assert resolution.status is ResolutionStatus.SKIPPED
    assert resolution.notice


@pytest.mark.parametrize("tool", ["pip", "uv"])
def test_python_resolvers_resolve_what_the_install_asks_for(tool: str, tmp_path: Path) -> None:
    """Bypass review R2-r1-1/6: the spec as written, resolution options and -c files go on."""
    runner = FakeRunner([*PREAMBLE[tool], failed("stop")], programs(tmp_path))
    resolver, _ = BUILDS[tool](runner, tmp_path)
    marker = 'os_name == "nt"'
    ref = PackageRef(PY.name("idna"), VersionSpec("==1.0"), Source.MANIFEST, ("all",), marker)
    request = InstallRequest(
        tool, PY.id, (), constraint_files=("c.txt",), resolver_options=("--pre",)
    )
    resolution = resolver.resolve(request, [ref])
    argv, _cwd, stdin = runner.calls[-1]
    assert "--pre" in argv
    assert any(a.endswith(str(Path("c.txt").absolute())) for a in argv)
    assert 'idna[all]==1.0; os_name == "nt"' in [*argv, *stdin.splitlines()]
    assert resolution.unresolved  # the tool failed: nothing is clean
