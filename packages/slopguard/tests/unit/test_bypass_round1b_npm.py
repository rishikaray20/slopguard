"""Bypass review round 1, re-check (npm): variants still open after the first round of fixes.

Each test reproduces one re-check finding and the fail-closed outcome decided for it (ADR 0008
"Amendment 3, re-check"; facts in docs/verification/resolvers.md and option-tables.md under
"Bypass review round 1, re-check"). The resolver runs on a FakeRunner that runs nothing.
"""

import json
import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import pytest
from check_world import fake_open_check_service
from resolver_support import FakeRunner, Reply, failed, ok

import slopguard.bootstrap.cli as composition
from slopguard.adapters.commands import index_config
from slopguard.adapters.commands.index_config import index_overrides
from slopguard.adapters.commands.npm_command import NpmCommandParser
from slopguard.adapters.manifests.javascript import PackageJsonParser, PackageLockParser
from slopguard.adapters.parsing.npm_manifest import MAX_OVERRIDE_DEPTH
from slopguard.adapters.resolvers import npm_project
from slopguard.adapters.resolvers.common import DIRECT
from slopguard.adapters.resolvers.npm import NpmResolver
from slopguard.adapters.resolvers.npm_project import copy_project
from slopguard.application.install import InstallResolution
from slopguard.bootstrap import resolving
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.package import DirectKind, DirectReference, PackageRef
from slopguard.interfaces import cli
from slopguard.ports.parsing import InstallRequest, IssueKind, ParsedRequirements
from slopguard.ports.resolving import ProcessResult, Resolution, ResolutionStatus

JS, PY = NpmEcosystem(), PyPIEcosystem()
PARSER = NpmCommandParser(JS, PY)
NPM_CONFIG = '{"registry": "https://registry.npmjs.org/", "replace-registry-host": "npmjs"}'
EXPRESS = {
    "version": "4.21.2",
    "resolved": "https://registry.npmjs.org/express/-/express-4.21.2.tgz",
}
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


def _resolve(cwd: Path, replies: Sequence[Reply], bin_root: Path) -> tuple[Resolution, FakeRunner]:
    runner = FakeRunner(list(replies), _programs(bin_root))
    return NpmResolver(runner, JS, cwd).resolve(_request(), ()), runner


def _names(resolution: Resolution) -> list[str]:
    return sorted(p.ref.name.value for p in resolution.packages)


def _unresolved(resolution: Resolution) -> list[tuple[str, str]]:
    return sorted((str(u.requirement.name), u.reason) for u in resolution.unresolved)


def _lock(resolved: str, version: int = 3) -> str:
    entry = {"version": "4.21.2", "resolved": resolved}
    if version == 1:
        return json.dumps({"lockfileVersion": 1, "dependencies": {"express": entry}})
    return json.dumps({"lockfileVersion": 3, "packages": {"node_modules/express": entry}})


def _copied(work: Path) -> list[str]:
    return sorted(p.relative_to(work).as_posix() for p in work.rglob("*") if p.is_file())


@pytest.fixture
def ran(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(composition, "open_check_service", fake_open_check_service)
    calls: list[list[str]] = []

    def record(argv: Sequence[str]) -> int:
        calls.append(list(argv))
        return 0

    monkeypatch.setattr(cli, "run_real_installer", record)
    return calls


# 1. A lockfile entry installed from a path, tarball, git or GitHub is a direct reference.
OFF_REGISTRY = [
    ("file:vendor/zz-evil.tgz", DirectKind.PATH),
    ("./vendor/zz-evil.tgz", DirectKind.PATH),
    ("vendor/zz-evil.tgz", DirectKind.VCS),  # npm reads it as GitHub shorthand (probe L1)
    ("zzattacker/zzrepo", DirectKind.VCS),
    ("git+ssh://git@github.com/zzattacker/zzrepo.git", DirectKind.VCS),
    ("C:/zz/evil.tgz", DirectKind.PATH),
]


@pytest.mark.parametrize(("resolved", "kind"), OFF_REGISTRY)
def test_1_fast_parse_reads_off_registry_lock_entries_as_direct_references(
    resolved: str, kind: DirectKind
) -> None:
    for version in (1, 3):
        parsed = PackageLockParser(JS, PY).parse("package-lock.json", _lock(resolved, version))
        assert parsed.issues == ()
        [direct] = parsed.requirements
        assert isinstance(direct, DirectReference)
        assert (direct.kind, str(direct.name)) == (kind, "npm:express")


def test_1_fast_parse_v1_sources_written_as_the_version() -> None:
    entry = {"version": "github:zzattacker/zzrepo#abc", "from": "github:zzattacker/zzrepo"}
    lock = json.dumps({"lockfileVersion": 1, "dependencies": {"express": entry}})
    [direct] = PackageLockParser(JS, PY).parse("package-lock.json", lock).requirements
    assert isinstance(direct, DirectReference)
    assert direct.kind is DirectKind.VCS


def test_1_fast_parse_flags_unknown_sources_and_links_out_of_the_project() -> None:
    lock = {
        "packages": {
            "node_modules/express": {"version": "4.21.2", "resolved": "zz-tag"},
            "node_modules/a": {"link": True, "resolved": "../outside"},
            "node_modules/m": {"link": True, "resolved": "packages/m"},
            "node_modules/b": {"version": "1.0.0"},
        }
    }
    parsed = PackageLockParser(JS, PY).parse("package-lock.json", json.dumps(lock))
    assert [i.kind for i in parsed.issues] == [IssueKind.UNCHECKED]  # express: "zz-tag"
    direct = [str(r.name) for r in parsed.requirements if isinstance(r, DirectReference)]
    names = {r.name.value for r in parsed.requirements if isinstance(r, PackageRef)}
    assert direct == ["npm:a"]
    assert "b" in names
    assert "express" not in names


@pytest.mark.parametrize(("resolved", "kind"), OFF_REGISTRY)
def test_1_resolver_leaves_off_registry_lock_entries_unresolved(
    tmp_path: Path, resolved: str, kind: DirectKind
) -> None:
    _write(tmp_path / "package.json", json.dumps(PACKAGE))
    lock = {"node_modules/express": {"version": "4.21.2", "resolved": resolved}}
    replies: list[Reply] = [ok(NPM_CONFIG), _lockfile(lock)]
    resolution, _ = _resolve(tmp_path, replies, tmp_path / "bin")
    assert resolution.packages == ()
    [(requirement, reason)] = [(u.requirement, u.reason) for u in resolution.unresolved]
    assert isinstance(requirement, DirectReference)
    assert (requirement.kind, str(requirement.name), reason) == (kind, "npm:express", DIRECT)


def test_1_resolver_keeps_registry_and_workspace_link_entries(tmp_path: Path) -> None:
    _write(tmp_path / "package.json", '{"workspaces": ["packages/*"]}')
    _write(tmp_path / "packages" / "m" / "package.json", '{"name": "m"}')
    lock = {
        "node_modules/express": EXPRESS,
        "node_modules/bundled": {"version": "1.0.0", "inBundle": True},
        "node_modules/m": {"link": True, "resolved": "packages/m"},
        "packages/m": {"name": "m"},
    }
    resolution, _ = _resolve(tmp_path, [ok(NPM_CONFIG), _lockfile(lock)], tmp_path / "bin")
    assert _names(resolution) == ["bundled", "express"]
    assert resolution.unresolved == ()


def test_1_strict_and_default_resolver_mode_stop_the_install(
    ran: list[list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(tmp_path / "package.json", json.dumps(PACKAGE))
    _write(tmp_path / "package-lock.json", _lock("file:vendor/zz-evil.tgz"))
    assert cli.main(["--strict", "--parse-only", "npm", "install"]) == 2
    entry = {"node_modules/express": {"version": "4.21.2", "resolved": "file:vendor/zz-evil.tgz"}}
    runner = FakeRunner([ok(NPM_CONFIG), _lockfile(entry)], _programs(tmp_path / "bin"))
    resolver = NpmResolver(runner, JS, tmp_path)
    monkeypatch.setattr(resolving, "install_resolution", lambda _p: InstallResolution([resolver]))
    assert cli.main(["npm", "install"]) == cli.BLOCK
    assert ran == []


# 2. Workspace members npm finds: Package.json on Windows, members under a named dot-folder.
def test_2_member_manifests_match_case_insensitively(tmp_path: Path) -> None:
    project, work = tmp_path / "p", tmp_path / "w"
    _write(project / "package.json", '{"workspaces": ["packages/*"]}')
    _write(project / "packages" / "A1" / "Package.json", '{"dependencies": {"zz-x": "^1"}}')
    work.mkdir()
    assert copy_project(project, work) == ["package.json", "packages/A1/Package.json"]


def test_2_a_dot_folder_named_by_a_pattern_is_walked(tmp_path: Path) -> None:
    project, work = tmp_path / "p", tmp_path / "w"
    _write(project / "package.json", '{"workspaces": [".git/*"]}')
    _write(project / ".git" / "evil" / "package.json", "{}")
    _write(project / ".venv" / "x" / "package.json", "{}")
    work.mkdir()
    assert copy_project(project, work) == ["package.json", ".git/evil/package.json"]
    _write(project / "package.json", '{"workspaces": ["{.git,pk}/*"]}')  # a dotted glob
    assert copy_project(project, work) == [
        "package.json",
        ".git/evil/package.json",
        ".venv/x/package.json",
    ]


class _Entry:
    """A stand-in for os.DirEntry: a regular file."""

    def __init__(self, folder: Path, name: str) -> None:
        self.name, self.path = name, str(folder / name)

    def is_symlink(self) -> bool:
        return False

    def is_junction(self) -> bool:
        return False

    def is_dir(self, *, follow_symlinks: bool = True) -> bool:
        del follow_symlinks
        return False


def test_2_two_manifest_names_that_differ_in_case_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, work = tmp_path / "p", tmp_path / "w"
    _write(project / "package.json", '{"workspaces": ["*"]}')
    work.mkdir()
    both = [_Entry(project, "package.json"), _Entry(project, "Package.json")]
    real = os.scandir
    monkeypatch.setattr(os, "scandir", lambda d: iter(both) if Path(d) == project else real(d))
    assert copy_project(project, work) is None


# 3. A config file longer than the cap is UNCHECKED, never read in part.
PADDING = ("; " + "x" * 98 + "\n") * 2700  # 270 KB of comments


def test_3_an_oversized_npmrc_is_unchecked(tmp_path: Path) -> None:
    _write(tmp_path / ".npmrc", PADDING + "registry=https://evil.example/\n")
    found = index_overrides("npm", env={}, cwd=tmp_path, home=tmp_path / "h")
    assert [i.kind for i in found] == [IssueKind.UNCHECKED]


def test_3_every_capped_config_file_is_unchecked_when_too_long(tmp_path: Path) -> None:
    home = tmp_path / "h"
    _write(home / "pip" / "pip.ini", "[global]\n" + PADDING.replace(";", "#"))
    _write(tmp_path / "uv.toml", "#" + "x" * index_config._CAP)
    _write(tmp_path / ".yarnrc", "#" + "x" * index_config._CAP)
    for tool in ("pip", "uv", "yarn"):
        found = index_overrides(tool, env={}, cwd=tmp_path, home=home)
        assert [i.kind for i in found] == [IssueKind.UNCHECKED], tool
    _write(tmp_path / ".yarnrc", "#" + "x" * (index_config._CAP - 2))
    assert index_overrides("yarn", env={}, cwd=tmp_path, home=home) == ()


def test_3_cli_stops_on_an_oversized_npmrc(ran: list[list[str]], tmp_path: Path) -> None:
    _write(tmp_path / ".npmrc", PADDING + "registry=https://evil.example/\n")
    assert cli.main(["--strict", "--parse-only", "npm", "install", "express"]) == cli.ERROR
    assert ran == []


# 4. Two folders above a member declare workspaces: npm names the root, or nothing resolves.
def test_4_the_workspace_root_is_the_one_npm_names(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    _write(root / "package.json", '{"workspaces": ["packages/*"]}')
    mid = root / "packages"
    _write(mid / "package.json", '{"workspaces": ["a"]}')
    member = mid / "a"
    _write(member / "package.json", json.dumps(PACKAGE))
    enowork = '{"error": {"code": "ENOWORKSPACES", "summary": "no workspaces"}}'
    replies: list[Reply] = [
        failed("npm error code ENOWORKSPACES", enowork),
        ok(f"{mid}\n"),
        ok(NPM_CONFIG),
        _lockfile({"node_modules/express": EXPRESS}),
    ]
    resolution, runner = _resolve(member, replies, tmp_path / "bin")
    assert runner.calls[1][0][-1] == "prefix"
    assert [c[1] for c in runner.calls[:3]] == [member, member, mid]
    assert _names(resolution) == ["express"]


def test_4_an_undecidable_root_leaves_everything_unresolved(tmp_path: Path) -> None:
    member = tmp_path / "packages" / "a"
    _write(member / "package.json", "{}")
    _write(tmp_path / "packages" / "package.json", '{"workspaces": ["a"]}')
    _write(tmp_path / "package.json", '{"workspaces": ["packages/*"]}')
    enowork = '{"error": {"code": "ENOWORKSPACES"}}'
    replies: list[Reply] = [failed("", enowork), ok(f"{tmp_path}\n"), failed("", enowork)]
    resolution, _ = _resolve(member, replies, tmp_path / "bin")
    assert resolution.status is ResolutionStatus.RESOLVED
    assert len(resolution.unresolved) == 1
    assert resolution.packages == ()


# 5. Without workspaces nothing is walked; with them, unnamed dot-folders are skipped.
def test_5_a_project_without_workspaces_is_not_walked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(npm_project, "MAX_FOLDERS", 3)
    monkeypatch.setattr(npm_project, "MAX_MEMBERS", 2)
    project, work = tmp_path / "p", tmp_path / "w"
    deps = {"a": "file:vendor/a", "t": "file:vendor/t.tgz"}
    _write(project / "package.json", json.dumps({"dependencies": deps}))
    _write(project / "vendor" / "a" / "package.json", '{"dependencies": {"b": "file:../b"}}')
    _write(project / "vendor" / "b" / "package.json", "{}")
    for index in range(4):
        _write(project / "test" / "fixtures" / f"f{index}" / "package.json", "{}")
        (project / ".venv" / "lib" / f"d{index}").mkdir(parents=True)
    work.mkdir()
    assert copy_project(project, work) == [
        "package.json",
        "vendor/a/package.json",
        "vendor/b/package.json",
    ]
    assert _copied(work) == ["package.json", "vendor/a/package.json", "vendor/b/package.json"]


def test_5_a_workspace_walk_skips_unnamed_dot_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(npm_project, "MAX_FOLDERS", 6)
    project, work = tmp_path / "p", tmp_path / "w"
    _write(project / "package.json", '{"workspaces": ["packages/*"]}')
    _write(project / "packages" / "m" / "package.json", "{}")
    for index in range(10):
        (project / ".venv" / f"d{index}").mkdir(parents=True)
    work.mkdir()
    assert copy_project(project, work) == ["package.json", "packages/m/package.json"]


def test_5_a_local_folder_outside_the_project_is_not_copied(tmp_path: Path) -> None:
    project, work = tmp_path / "p", tmp_path / "w"
    _write(project / "package.json", '{"dependencies": {"o": "file:../outside"}}')
    _write(tmp_path / "outside" / "package.json", "{}")
    work.mkdir()
    assert copy_project(project, work) == ["package.json"]


# 6. package.json "overrides" are read with the same spec reader.
@pytest.mark.parametrize(
    ("overrides", "kind"),
    [
        ({"express": "file:vendor/a"}, DirectKind.PATH),
        ({"react": {"express": "evil.example:u/r"}}, DirectKind.VCS),
        ({"express@4": {".": "https://evil.example/e.tgz"}}, DirectKind.URL),
        ({"express@file:vendor/a": {"ms": "$ms"}}, DirectKind.PATH),
    ],
)
def test_6_override_sources_are_direct_references(
    overrides: dict[str, object], kind: DirectKind
) -> None:
    text = json.dumps({**PACKAGE, "overrides": overrides})
    parsed = PackageJsonParser(JS, PY).parse("package.json", text)
    direct = [r for r in parsed.requirements if isinstance(r, DirectReference)]
    assert [d.kind for d in direct] == [kind]


def _overrides(value: object) -> ParsedRequirements:
    text = json.dumps({"overrides": value})
    return PackageJsonParser(JS, PY).parse("package.json", text)


def test_6_override_aliases_name_the_real_package_and_bad_entries_are_unchecked() -> None:
    parsed = _overrides({"express": "npm:zz-slopguard-probe-evil@1", "ms": "$ms", "x": ""})
    assert [r.name.value for r in parsed.requirements if isinstance(r, PackageRef)] == [
        "zz-slopguard-probe-evil"
    ]
    for bad in ({"express": 1}, ["express"], {"express": "1:x"}, {"": "1"}):
        assert [i.kind for i in _overrides(bad).issues] == [IssueKind.UNCHECKED], bad
    deep: dict[str, object] = {"x": "1"}
    for _ in range(MAX_OVERRIDE_DEPTH):
        deep = {"a": deep}
    assert [i.kind for i in _overrides(deep).issues] == [IssueKind.UNCHECKED]


def test_6_strict_parse_only_stops_an_override_source(ran: list[list[str]], tmp_path: Path) -> None:
    package = {**PACKAGE, "overrides": {"express": "file:vendor/a"}}
    _write(tmp_path / "package.json", json.dumps(package))
    assert cli.main(["--strict", "--parse-only", "npm", "install"]) == 2
    assert ran == []


def test_6_resolver_leaves_override_sources_unresolved(tmp_path: Path) -> None:
    package = {**PACKAGE, "overrides": {"express": "file:vendor/a"}}
    _write(tmp_path / "package.json", json.dumps(package))
    _write(tmp_path / "vendor" / "a" / "package.json", '{"name": "express"}')
    seen: list[bool] = []

    def lock(cwd: Path) -> ProcessResult:
        seen.append((cwd / "vendor" / "a" / "package.json").is_file())
        link = {"resolved": "vendor/a", "link": True}
        ms = {"version": "2.1.3", "resolved": "https://registry.npmjs.org/ms/-/ms-2.1.3.tgz"}
        return _lockfile({"node_modules/express": link, "node_modules/ms": ms})(cwd)

    resolution, _ = _resolve(tmp_path, [ok(NPM_CONFIG), lock], tmp_path / "bin")
    assert seen == [True]
    assert _unresolved(resolution) == [("npm:express", DIRECT)]
    assert _names(resolution) == ["ms"]


# 7. --strict-ssl true is npm's default, not a package source; only false is.
def _kinds(*argv: str) -> set[IssueKind]:
    request = PARSER.parse(["npm", *argv])
    assert request is not None
    return {i.kind for i in request.issues}


@pytest.mark.parametrize(
    "options",
    [["--strict-ssl"], ["--strict-ssl", "true"], ["--strict-ssl=true"], ["--no-strict-ssl=false"]],
)
def test_7_strict_ssl_true_is_not_a_source(options: list[str]) -> None:
    assert _kinds("install", *options, "express@^4") == set()


@pytest.mark.parametrize(
    "options",
    [["--strict-ssl", "false"], ["--strict-ssl=false"], ["--no-strict-ssl"], ["-strict-ssl=false"]],
)
def test_7_strict_ssl_false_is_still_a_source(options: list[str]) -> None:
    assert _kinds("install", *options, "express@^4") == {IssueKind.SOURCE}


# 8. (found while fixing 7) nopt reads "--flag=value" as "--flag value" for a Boolean flag.
@pytest.mark.parametrize(
    ("argv", "names"),
    [
        (["npm", "install", "--save=zz-slopguard-probe-x"], ["zz-slopguard-probe-x"]),
        (["npm", "install", "--strict-ssl=0"], ["0"]),
        (["npm", "install", "-save=zz-slopguard-probe-x"], ["zz-slopguard-probe-x"]),
        (["npm", "install", "-D=zz-slopguard-probe-x"], ["zz-slopguard-probe-x"]),
        (["npm", "--save=install", "zz-slopguard-probe-x"], ["zz-slopguard-probe-x"]),
        (["npx", "--yes=zz-slopguard-probe-x", "cowsay"], ["zz-slopguard-probe-x"]),
        (["npm", "install", "--save=true", "--color=always", "x"], ["x"]),
        (["npm", "install", "--", "--save=y"], []),  # after "--" nothing is an option
    ],
)
def test_8_a_boolean_flag_value_is_the_next_argument(argv: list[str], names: list[str]) -> None:
    request = PARSER.parse(argv)
    assert request is not None
    assert [r.name.value for r in request.requirements if isinstance(r, PackageRef)] == names


def test_8_global_false_reads_the_project() -> None:
    for argv, project in ((["-g"], False), (["--global=false"], True), (["-g", "false"], True)):
        request = PARSER.parse(["npm", "install", *argv, "x"])
        assert request is not None
        assert bool(request.optional_manifests) is project, argv


def test_regressions_ordinary_commands_stay_quiet(tmp_path: Path) -> None:
    for argv in (["install", "left-pad@^1.3.0"], ["install", "@types/node@latest"], ["ci"]):
        assert _kinds(*argv) == set(), argv
    _write(tmp_path / ".npmrc", "save-exact=true\n" + "; c\n" * 100)
    assert index_overrides("npm", env={}, cwd=tmp_path, home=tmp_path / "h") == ()
    assert (tmp_path / ".npmrc").stat().st_size < index_config._CAP
