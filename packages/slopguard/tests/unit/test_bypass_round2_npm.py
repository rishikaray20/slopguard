"""Bypass review round 2: R2-r2-1 (a network word in a warning) and R2-r2-2 (node_modules).

R2-r2-1. pip and uv echo an extra's name in a warning, and npm echoes unknown ``.npmrc`` keys,
on a run that succeeded; a network-shaped word there (``getaddrinfo``, ``ENOTFOUND``) made
slopguard skip resolver mode and check only the named packages, even with ``--strict``. Now a
run is offline only when it failed and the tool's own failure lines say so, and under
``--strict`` a skipped resolution stops the install unless the user asked for it.

R2-r2-2. Without a lockfile npm builds on the installed node_modules tree and fetches the
dependencies declared in its package.json files, which the throwaway copy never holds. Now the
resolver fails closed whenever npm would not build from a lockfile and node_modules holds a
package. (ADR 0008 amendment 4; facts in docs/verification/resolvers.md, round 2.)
Real resolvers run on a FakeRunner that records argv and runs nothing.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import pytest
from check_world import fake_open_check_service
from resolver_support import FakeRunner, failed, inspected, ok, would_install

import slopguard.bootstrap.cli as composition
from slopguard.adapters.commands.npm_command import NpmCommandParser
from slopguard.adapters.resolvers.common import NEEDS_BUILD
from slopguard.adapters.resolvers.npm import NpmResolver
from slopguard.adapters.resolvers.pip import PipResolver
from slopguard.adapters.resolvers.uv import UvResolver
from slopguard.application.install import InstallResolution
from slopguard.bootstrap import resolving
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.package import PackageRef, Requirement, Source
from slopguard.interfaces import cli
from slopguard.ports.parsing import InstallRequest
from slopguard.ports.resolving import (
    DependencyResolver,
    ProcessResult,
    Resolution,
    ResolutionStatus,
)

PY, JS = PyPIEcosystem(), NpmEcosystem()
PIP, UV = {"pip": "/bin/pip"}, {"uv": "/bin/uv"}
NPM_CONFIG = '{"registry": "https://registry.npmjs.org/", "replace-registry-host": "npmjs"}'
PIP_EXTRA_WARNING = "WARNING: requests 2.32.3 does not provide the extra 'getaddrinfo'\n"
UV_EXTRA_WARNING = (
    "Resolved 2 packages in 18ms\n"
    "warning: The package `requests==2.32.3` does not have an extra named `enotfound`\n"
)
NPM_KEY_WARNING = (
    'npm warn Unknown project config "getaddrinfo". This will stop working in the next major '
    "version of npm.\n"
)
INSTALLED = (
    "npm would build on the installed node_modules tree, which slopguard does not read; "
    "add a lockfile or remove node_modules"
)
EXPRESS = "https://registry.npmjs.org/express/-/express-4.21.2.tgz"
LOCK = {"node_modules/express": {"version": "4.21.2", "resolved": EXPRESS}}
EVIL = "https://registry.npmjs.org/zz-unknown-transitive/-/zz-unknown-transitive-1.0.0.tgz"
WITH_EVIL = LOCK | {"node_modules/zz-unknown-transitive": {"version": "1.0.0", "resolved": EVIL}}


DRY_RUN = would_install("requests==2.32.3", "evil-pkg==1.0")


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def _report(*names: str) -> str:
    install = [
        {
            "metadata": {"name": name, "version": "2.32.3"},
            "download_info": {"url": f"https://files.pythonhosted.org/{name}.whl"},
        }
        for name in names
    ]
    return json.dumps({"version": "1", "install": install})


def _programs(root: Path) -> dict[str, str]:
    cli_js = _write(root / "nodejs" / "node_modules" / "npm" / "bin" / "npm-cli.js", "// not run")
    return {"npm": str(cli_js.parents[3] / "npm.cmd"), "node": str(root / "node.exe")}


def _lockfile(packages: Mapping[str, object], stderr: str = "") -> Callable[[Path], ProcessResult]:
    """Reply as npm does in the copy: a lockfile, ``{"added": 0}`` on stdout, warnings."""

    def write(cwd: Path) -> ProcessResult:
        lock = {"lockfileVersion": 3, "packages": {"": {"name": "app"}, **packages}}
        _write(cwd / "package-lock.json", json.dumps(lock))
        return ok('{"added": 0}', stderr)

    return write


def _ref(ecosystem: PyPIEcosystem | NpmEcosystem, name: str) -> PackageRef:
    return PackageRef(ecosystem.name(name), None, Source.INSTALL_COMMAND)


def _names(resolution: Resolution) -> list[str]:
    return sorted(p.ref.name.value for p in resolution.packages)


def _reasons(resolution: Resolution) -> list[tuple[str, str]]:
    return [(str(u.requirement.name), u.reason) for u in resolution.unresolved]


def _python(resolver: DependencyResolver, tool: str, *refs: Requirement) -> Resolution:
    return resolver.resolve(InstallRequest(tool, PY.id, refs), refs)


def _npm_request(*argv: str) -> InstallRequest:
    request = NpmCommandParser(JS, PY).parse(["npm", "install", *argv])
    assert request is not None
    return request


@pytest.fixture
def wrapper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Set up a project over the fake registry world; return the installer calls made."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(composition, "open_check_service", fake_open_check_service)
    ran: list[list[str]] = []

    def record(argv: Sequence[str]) -> int:
        ran.append(list(argv))
        return 0

    monkeypatch.setattr(cli, "run_real_installer", record)
    return ran


def _use(monkeypatch: pytest.MonkeyPatch, resolver: DependencyResolver) -> None:
    monkeypatch.setattr(resolving, "install_resolution", lambda _p: InstallResolution([resolver]))


# R2-r2-1: a successful run is read, whatever its warnings say.


def test_r2_r2_1_a_successful_resolve_with_a_network_word_in_a_warning_is_not_skipped(
    tmp_path: Path,
) -> None:
    pip = FakeRunner(
        [ok(), ok(_report("requests", "evil-pkg"), PIP_EXTRA_WARNING), inspected()], PIP
    )
    resolution = _python(PipResolver(pip, PY), "pip", _ref(PY, "requests"))
    assert resolution.status is ResolutionStatus.RESOLVED
    assert _names(resolution) == ["evil-pkg", "requests"]
    uv = FakeRunner([ok("requests==2.32.3\nevil-pkg==1.0\n", UV_EXTRA_WARNING), DRY_RUN], UV)
    resolution = _python(UvResolver(uv, PY), "uv", _ref(PY, "requests"))
    assert resolution.status is ResolutionStatus.RESOLVED
    assert _names(resolution) == ["evil-pkg", "requests"]
    _write(tmp_path / "package.json", '{"name": "app", "dependencies": {"express": "^4"}}')
    _write(tmp_path / ".npmrc", "getaddrinfo=1\n")
    npm = FakeRunner(
        [ok(NPM_CONFIG), _lockfile(WITH_EVIL, NPM_KEY_WARNING)], _programs(tmp_path / "bin")
    )
    resolution = NpmResolver(npm, JS, tmp_path).resolve(_npm_request(), ())
    assert resolution.status is ResolutionStatus.RESOLVED
    assert _names(resolution) == ["express", "zz-unknown-transitive"]


@pytest.mark.parametrize(
    ("tool", "programs", "stderr"),
    [
        (
            "pip",
            PIP,
            PIP_EXTRA_WARNING + "ERROR: Could not find a version that satisfies the requirement "
            "sdist-only (from versions: none)\nERROR: No matching distribution found for "
            "sdist-only\n",
        ),
        (
            "uv",
            UV,
            UV_EXTRA_WARNING + "error: No solution found when resolving dependencies\n  cause: "
            "Because sdist-only was not found in the package registry and you require "
            "sdist-only, we can conclude that your requirements are unsatisfiable.\n",
        ),
    ],
)
def test_r2_r2_1_a_failed_run_whose_only_network_word_is_echoed_text_is_not_offline(
    tool: str, programs: dict[str, str], stderr: str
) -> None:
    """Only the tool's own connection-failure lines count, never an echoed name or extra."""
    first = ProcessResult(1, "", stderr)
    retry = ok(_report("requests")) if tool == "pip" else ok("requests==2.32.3\n")
    preamble = [ok()] if tool == "pip" else []
    extra = inspected() if tool == "pip" else would_install("requests==2.32.3")
    runner = FakeRunner([*preamble, first, retry, extra], programs)
    resolver = PipResolver(runner, PY) if tool == "pip" else UvResolver(runner, PY)
    resolution = _python(resolver, tool, _ref(PY, "requests"), _ref(PY, "sdist-only"))
    assert resolution.status is ResolutionStatus.RESOLVED
    assert _reasons(resolution) == [("pypi:sdist-only", NEEDS_BUILD)]


def test_r2_r2_1_npm_trusts_its_json_error_code_over_echoed_words(tmp_path: Path) -> None:
    _write(tmp_path / "package.json", '{"name": "app", "dependencies": {"express": "^4"}}')
    eresolve = '{"error": {"code": "ERESOLVE", "summary": "could not resolve"}}'
    stderr = NPM_KEY_WARNING + "npm error code ERESOLVE\nnpm error ENOTFOUND getaddrinfo\n"
    runner = FakeRunner([ok(NPM_CONFIG), failed(stderr, eresolve)], _programs(tmp_path / "bin"))
    resolution = NpmResolver(runner, JS, tmp_path).resolve(_npm_request(), ())
    assert resolution.status is ResolutionStatus.RESOLVED
    assert resolution.unresolved  # a failure that is not the network fails closed


@pytest.mark.parametrize("strict", [[], ["--strict"]])
def test_r2_r2_1_cli_pip_and_uv_extra_named_after_a_network_error_is_checked(
    strict: list[str], wrapper: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    pip = FakeRunner(
        [ok(), ok(_report("requests", "evil-pkg"), PIP_EXTRA_WARNING), inspected()], PIP
    )
    _use(monkeypatch, PipResolver(pip, PY))
    assert cli.main([*strict, "pip", "install", "requests[getaddrinfo]"]) == cli.BLOCK
    uv = FakeRunner([ok("requests==2.32.3\nevil-pkg==1.0\n", UV_EXTRA_WARNING), DRY_RUN], UV)
    _use(monkeypatch, UvResolver(uv, PY))
    assert cli.main([*strict, "uv", "pip", "install", "requests[enotfound]"]) == cli.BLOCK
    assert wrapper == []


def test_r2_r2_1_cli_npmrc_key_named_after_a_network_error_is_checked(
    wrapper: list[list[str]], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _write(tmp_path / "package.json", '{"name": "app", "dependencies": {"express": "^4.21.2"}}')
    _write(tmp_path / ".npmrc", "getaddrinfo=1\n")
    for argv in (["npm", "install"], ["--strict", "npm", "install"]):
        runner = FakeRunner(
            [ok(NPM_CONFIG), _lockfile(WITH_EVIL, NPM_KEY_WARNING)], _programs(tmp_path / "bin")
        )
        _use(monkeypatch, NpmResolver(runner, JS, tmp_path))
        assert cli.main(argv) == cli.BLOCK
    assert wrapper == []


def test_r2_r2_1_strict_stops_an_install_whose_resolution_was_skipped(
    wrapper: list[list[str]], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A skip is never silently clean under --strict; --offline and --parse-only are the user's."""
    retrying = (
        "WARNING: Retrying (Retry(total=0, connect=None, read=None, redirect=None, status=None)) "
        "after connection broken by 'NewConnectionError(\"HTTPSConnection(host='pypi.org', "
        "port=443): Failed to establish a new connection: [Errno 11001] getaddrinfo failed\")': "
        "/simple/requests/\nERROR: No matching distribution found for requests\n"
    )
    _use(monkeypatch, PipResolver(FakeRunner([ok(), failed(retrying)], PIP), PY))
    assert cli.main(["--strict", "pip", "install", "requests"]) == cli.ERROR
    err = capsys.readouterr().err
    assert "resolver mode skipped (pip could not reach the registry" in err
    assert "install stopped" in err
    assert wrapper == []
    _use(monkeypatch, PipResolver(FakeRunner([ok(), failed(retrying)], PIP), PY))
    assert cli.main(["pip", "install", "requests"]) == 0  # the default keeps the fallback
    assert cli.main(["--strict", "--offline", "pip", "install", "requests"]) == 0
    assert cli.main(["--strict", cli.PARSE_ONLY, "pip", "install", "requests"]) == 0
    assert len(wrapper) == 3


# R2-r2-2: npm builds on node_modules when it has no lockfile to build from.


def _planted(project: Path, where: str = "node_modules/express") -> None:
    _write(project / "package.json", '{"name": "app", "dependencies": {"express": "^4.21.2"}}')
    planted = {"name": "express", "version": "4.21.2", "dependencies": {"zz-planted": "^1.0.0"}}
    _write(project / where / "package.json", json.dumps(planted))


def _no_lockfile(_: Path) -> None:
    return None


def _empty_lockfile(project: Path) -> None:
    _write(project / "package-lock.json", "")


def _unparseable_lockfile(project: Path) -> None:
    _write(project / "package-lock.json", "{")


def _null_lockfile(project: Path) -> None:
    _write(project / "package-lock.json", "null")


def _bad_shrinkwrap(project: Path) -> None:
    """Write a bad npm-shrinkwrap.json: npm reads it first, so npm is left without a lock."""
    _write(project / "package-lock.json", json.dumps({"lockfileVersion": 3, "packages": {}}))
    _write(project / "npm-shrinkwrap.json", "{")


@pytest.mark.parametrize(
    "lockfile",
    [_no_lockfile, _empty_lockfile, _unparseable_lockfile, _null_lockfile, _bad_shrinkwrap],
)
def test_r2_r2_2_npm_fails_closed_on_node_modules_without_a_lockfile(
    tmp_path: Path, lockfile: Callable[[Path], None]
) -> None:
    project = tmp_path / "project"
    _planted(project)
    lockfile(project)
    runner = FakeRunner([ok(NPM_CONFIG), _lockfile(LOCK)], _programs(tmp_path / "bin"))
    resolution = NpmResolver(runner, JS, project).resolve(_npm_request(), ())
    assert resolution.packages == ()
    [(_, reason)] = _reasons(resolution)
    assert reason == INSTALLED
    assert len(runner.calls) == 1  # npm is never asked: its answer would not be the install's


@pytest.mark.parametrize(
    ("config", "argv"),
    [
        ({"package-lock": False}, ()),
        ({"shrinkwrap": False}, ()),
        ({}, ("--no-package-lock",)),
        ({}, ("--package-lock=false",)),
        ({}, ("--no-shrinkwrap",)),
    ],
)
def test_r2_r2_2_a_lockfile_npm_is_told_to_ignore_does_not_count(
    tmp_path: Path, config: dict[str, object], argv: tuple[str, ...]
) -> None:
    """With package-lock off, npm ignores the lockfile and builds on node_modules (BN26)."""
    project = tmp_path / "project"
    _planted(project)
    _write(project / "package-lock.json", json.dumps({"lockfileVersion": 3, "packages": {}}))
    settings = ok(json.dumps(json.loads(NPM_CONFIG) | config))
    runner = FakeRunner([settings, _lockfile(LOCK)], _programs(tmp_path / "bin"))
    resolution = NpmResolver(runner, JS, project).resolve(_npm_request(*argv), ())
    assert resolution.packages == ()
    assert [r for _, r in _reasons(resolution)] == [INSTALLED]


@pytest.mark.parametrize(
    "where",
    [
        "node_modules/@scope/express",
        "packages/a/node_modules/express",
    ],
)
def test_r2_r2_2_scoped_and_workspace_member_trees_count(tmp_path: Path, where: str) -> None:
    project = tmp_path / "project"
    _planted(project, where)
    _write(project / "package.json", '{"name": "app", "workspaces": ["packages/*"]}')
    _write(project / "packages" / "a" / "package.json", '{"name": "a", "version": "1.0.0"}')
    runner = FakeRunner([ok(NPM_CONFIG), _lockfile(LOCK)], _programs(tmp_path / "bin"))
    resolution = NpmResolver(runner, JS, project).resolve(_npm_request(), ())
    assert [r for _, r in _reasons(resolution)] == [INSTALLED]


def test_r2_r2_2_a_root_with_only_node_modules_counts(tmp_path: Path) -> None:
    """Fail closed where npm's prefix is a folder with node_modules and no package.json (BN8)."""
    project = tmp_path / "project"
    _planted(project)
    (project / "package.json").unlink()
    runner = FakeRunner([ok(NPM_CONFIG), _lockfile(LOCK)], _programs(tmp_path / "bin"))
    resolution = NpmResolver(runner, JS, project).resolve(_npm_request("express@^4"), ())
    assert _reasons(resolution) == [("npm:express", INSTALLED)]


@pytest.mark.parametrize("strict", [[], ["--strict"]])
def test_r2_r2_2_cli_a_planted_node_modules_tree_stops_the_install(
    strict: list[str], wrapper: list[list[str]], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _planted(tmp_path)
    runner = FakeRunner([ok(NPM_CONFIG), _lockfile(LOCK)], _programs(tmp_path / "bin"))
    _use(monkeypatch, NpmResolver(runner, JS, tmp_path))
    assert cli.main([*strict, "npm", "install"]) == cli.BLOCK
    assert wrapper == []
