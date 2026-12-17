"""Bypass review round 1, second re-check: the last variants found open after the re-check fixes.

1. npm installs a lockfile entry with no ``resolved`` from its ``version`` when that is a git or
   path spec (arborist reify.js); the resolver must leave it unresolved, like ``resolved``.
2. A workspace pattern holding a dot inside a glob (``[.]hidden/*``) names dot-folders.
3. ``UV_CONFIG_FILE``, ``UV_WORKING_DIR`` and ``UV_PROJECT`` make uv read a config file or a
   project the scan does not read; ``--config-file`` likewise. All are unchecked (exit 3).
4. uv reads ``$XDG_CONFIG_DIRS/uv/uv.toml`` on POSIX; the scan reads it too.
(ADR 0008 amendment 3, second re-check.)
"""

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import pytest
from check_world import fake_open_check_service
from resolver_support import FakeRunner, ok

import slopguard.bootstrap.cli as composition
from slopguard.adapters.commands.index_config import index_overrides
from slopguard.adapters.resolvers.common import DIRECT
from slopguard.adapters.resolvers.npm import NpmResolver
from slopguard.adapters.resolvers.npm_project import copy_project
from slopguard.domain.ecosystem import NpmEcosystem
from slopguard.domain.package import DirectKind, DirectReference
from slopguard.interfaces import cli
from slopguard.ports.parsing import InstallRequest, IssueKind
from slopguard.ports.resolving import ProcessResult

JS = NpmEcosystem()
NPM_CONFIG = '{"registry": "https://registry.npmjs.org/"}'
PACKAGE = {"name": "app", "version": "1.0.0", "dependencies": {"express": "^4.21.2"}}


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def _programs(root: Path) -> dict[str, str]:
    cli_js = _write(root / "nodejs" / "node_modules" / "npm" / "bin" / "npm-cli.js", "// not run")
    return {"npm": str(cli_js.parents[3] / "npm.cmd"), "node": str(root / "node.exe")}


def _lockfile(packages: Mapping[str, object]) -> Callable[[Path], ProcessResult]:
    def write(cwd: Path) -> ProcessResult:
        lock = {"lockfileVersion": 3, "packages": {"": {"name": "x"}, **packages}}
        _write(cwd / "package-lock.json", json.dumps(lock))
        return ok('{"added": 0}')

    return write


def _request() -> InstallRequest:
    manifests = ("package.json", "package-lock.json")
    return InstallRequest("npm", JS.id, (), optional_manifests=manifests)


@pytest.mark.parametrize(
    ("version", "kind"),
    [
        ("file:vendor/zz-slopguard-probe-evil.tgz", DirectKind.PATH),
        ("github:zzattacker/zzrepo#0123456789abcdef", DirectKind.VCS),
    ],
)
def test_1_a_version_that_is_a_source_is_unresolved(
    tmp_path: Path, version: str, kind: DirectKind
) -> None:
    _write(tmp_path / "package.json", json.dumps(PACKAGE | {"dependencies": {"express": "*"}}))
    lock = {"node_modules/express": {"version": version}}
    runner = FakeRunner([ok(NPM_CONFIG), _lockfile(lock)], _programs(tmp_path / "bin"))
    resolution = NpmResolver(runner, JS, tmp_path).resolve(_request(), ())
    assert resolution.packages == ()
    [(requirement, reason)] = [(u.requirement, u.reason) for u in resolution.unresolved]
    assert isinstance(requirement, DirectReference)
    assert (requirement.kind, str(requirement.name), reason) == (kind, "npm:express", DIRECT)


def test_1_a_registry_version_without_resolved_is_still_a_package(tmp_path: Path) -> None:
    _write(tmp_path / "package.json", json.dumps(PACKAGE))
    lock = {"node_modules/express": {"version": "4.21.2"}}
    runner = FakeRunner([ok(NPM_CONFIG), _lockfile(lock)], _programs(tmp_path / "bin"))
    resolution = NpmResolver(runner, JS, tmp_path).resolve(_request(), ())
    assert [p.ref.name.value for p in resolution.packages] == ["express"]
    assert resolution.unresolved == ()


@pytest.mark.parametrize("pattern", ["[.]hidden/*", "packages/[.]x", "{[.]hidden,pk}/*"])
def test_2_a_dot_inside_a_glob_class_names_dot_folders(tmp_path: Path, pattern: str) -> None:
    project, work = tmp_path / "p", tmp_path / "w"
    _write(project / "package.json", json.dumps({"workspaces": [pattern]}))
    _write(project / ".hidden" / "m" / "package.json", "{}")
    _write(project / "packages" / ".x" / "package.json", "{}")
    work.mkdir()
    copied = copy_project(project, work)
    assert copied is not None
    assert ".hidden/m/package.json" in copied
    assert "packages/.x/package.json" in copied


def test_2_a_plain_workspace_pattern_still_skips_dot_folders(tmp_path: Path) -> None:
    project, work = tmp_path / "p", tmp_path / "w"
    _write(project / "package.json", '{"workspaces": ["packages/*"]}')
    _write(project / ".venv" / "x" / "package.json", "{}")
    work.mkdir()
    assert copy_project(project, work) == ["package.json"]


@pytest.mark.parametrize("variable", ["UV_CONFIG_FILE", "UV_WORKING_DIR", "UV_PROJECT"])
def test_3_uv_environment_that_moves_config_or_project_is_unchecked(
    tmp_path: Path, variable: str
) -> None:
    found = index_overrides("uv", env={variable: "other"}, cwd=tmp_path, home=tmp_path / "h")
    assert [i.kind for i in found] == [IssueKind.UNCHECKED]
    assert variable.lower() in found[0].location.lower()


@pytest.fixture
def wrapper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(composition, "open_check_service", fake_open_check_service)
    ran: list[list[str]] = []

    def record(argv: Sequence[str]) -> int:
        ran.append(list(argv))
        return 0

    monkeypatch.setattr(cli, "run_real_installer", record)
    return ran


@pytest.mark.parametrize(
    "argv",
    [
        ["uv", "--config-file", "evil.toml", "pip", "install", "requests"],
        ["uv", "pip", "install", "--config-file=evil.toml", "requests"],
        ["uv", "add", "--config-file", "evil.toml", "requests"],
    ],
)
def test_3_uv_config_file_option_stops_the_install(
    wrapper: list[list[str]], tmp_path: Path, argv: list[str]
) -> None:
    _write(tmp_path / "evil.toml", '[[dependency-metadata]]\nname = "requests"\n')
    _write(tmp_path / "pyproject.toml", '[project]\nname = "app"\nversion = "0"\n')
    assert cli.main(argv) == cli.ERROR
    assert wrapper == []


def test_4_uv_reads_the_xdg_system_config(tmp_path: Path) -> None:
    system = tmp_path / "xdg"
    _write(system / "uv" / "uv.toml", "no-binary = true\n")
    env = {"XDG_CONFIG_DIRS": str(system)}
    found = index_overrides("uv", env=env, cwd=tmp_path / "p", home=tmp_path / "h")
    assert [i.kind for i in found] == [IssueKind.UNCHECKED]
    assert "xdg" in found[0].location
