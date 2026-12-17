"""Bypass review round 1 (npm): specs, .npmrc, lockfiles and the throwaway copy.

Each test reproduces one confirmed finding (R1-r1-1, R1-r1-4, R1-r1-5, R2-r1-2, R2-r1-3,
R2-r1-4, R2-r1-5, R2-r1-7); npm's behaviour is recorded in docs/verification/resolvers.md.
"""

import json
import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import pytest
from check_world import fake_open_check_service
from hypothesis import given, settings
from hypothesis import strategies as st
from resolver_support import FakeRunner, Reply, failed, ok

import slopguard.bootstrap.cli as composition
from slopguard.adapters.commands.index_config import index_overrides
from slopguard.adapters.commands.npm_command import NpmCommandParser
from slopguard.adapters.manifests.javascript import PackageJsonParser, PackageLockParser
from slopguard.adapters.parsing.npm_spec import parse_npm_spec
from slopguard.adapters.resolvers.common import DIRECT
from slopguard.adapters.resolvers.npm import NpmResolver
from slopguard.adapters.resolvers.npm_project import copy_project
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.package import DirectKind, DirectReference, PackageRef, Source
from slopguard.interfaces import cli
from slopguard.ports.parsing import InstallRequest, IssueKind, ParseIssue
from slopguard.ports.resolving import ProcessResult, Resolution, ResolutionStatus

JS, PY = NpmEcosystem(), PyPIEcosystem()
PARSER = NpmCommandParser(JS, PY)
NPM_CONFIG = '{"registry": "https://registry.npmjs.org/", "replace-registry-host": "npmjs"}'
EXPRESS = {
    "version": "4.21.2",
    "resolved": "https://registry.npmjs.org/express/-/express-4.21.2.tgz",
}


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


def _resolve(project: Path, replies: Sequence[Reply], bin_root: Path) -> Resolution:
    runner = FakeRunner(list(replies), _programs(bin_root))
    return NpmResolver(runner, JS, project).resolve(_request(), ())


def _names(resolution: Resolution) -> list[str]:
    return sorted(p.ref.name.value for p in resolution.packages)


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


# R1-r1-1: npm-package-arg reads these as git, tarball or directory sources, not as "react".
@pytest.mark.parametrize(
    ("spec", "kind"),
    [
        ("react@evil.example:attacker/repo", DirectKind.VCS),
        ("react@git@github.com:attacker/repo", DirectKind.VCS),
        ("react@vendor.tar", DirectKind.PATH),
        ("react@C:/zz/evil", DirectKind.PATH),
        ("react@sub/dir/evil", DirectKind.PATH),
        ("react@..\\zz\\evil", DirectKind.PATH),
        ("react@ssh:host/x", DirectKind.URL),
        ("react@link:../evil", DirectKind.PATH),
    ],
)
def test_r1_r1_1_non_registry_specs_are_direct_references(spec: str, kind: DirectKind) -> None:
    request = PARSER.parse(["npm", "install", spec])
    assert request is not None
    [requirement] = request.requirements
    assert isinstance(requirement, DirectReference)
    assert requirement.kind is kind


@pytest.mark.parametrize("spec", ["react@1:evil", "react@%65vil", "react@a#b", "x@npm:./y"])
def test_r1_r1_1_unreadable_versions_are_unchecked(spec: str) -> None:
    request = PARSER.parse(["npm", "install", spec])
    assert request is not None
    assert request.requirements == ()
    assert [i.kind for i in request.issues] == [IssueKind.UNCHECKED]


@pytest.mark.parametrize(
    ("spec", "name"),
    [
        ("react@^18", "react"),
        ("react@latest", "react"),
        ("react@>= 1.2.3 < 2", "react"),
        ("react@1.2 - 2.0.0", "react"),
        ("react@~1.2.3-beta.1+b || 2.x", "react"),
        ("@types/node@*", "@types/node"),
        ("alias@npm:real@1", "real"),
        ("alias@NPM:@s/real@next", "@s/real"),
        ("react@", "react"),
    ],
)
def test_r1_r1_1_registry_specs_still_name_the_package(spec: str, name: str) -> None:
    request = PARSER.parse(["npm", "install", spec])
    assert request is not None
    assert [r.name.value for r in request.requirements if isinstance(r, PackageRef)] == [name]


def test_r1_r1_1_manifest_specs_use_the_same_rules() -> None:
    deps = {"react": "evil.example:attacker/repo", "a": "vendor.tar", "b": "1:x"}
    parsed = PackageJsonParser(JS, PY).parse("package.json", json.dumps({"dependencies": deps}))
    assert not any(isinstance(r, PackageRef) for r in parsed.requirements)
    assert [i.kind for i in parsed.issues] == [IssueKind.UNCHECKED]


def test_r1_r1_1_strict_parse_only_no_longer_hands_the_git_spec_to_npm(
    ran: list[list[str]],
) -> None:
    assert cli.main(["--strict", "--parse-only", "npm", "install", "express@^4"]) == 0
    argv = ["npm", "install", "express@evil.example:attacker/repo"]
    assert cli.main(["--strict", "--parse-only", *argv]) == 2  # a direct reference warns
    assert cli.main(["--parse-only", "npm", "install", "express@1:x"]) == cli.ERROR
    assert ran == [["npm", "install", "express@^4"]]


# R1-r1-4: the project .npmrc is read the way ini 6 and @npmcli/config read it.
@pytest.mark.parametrize(
    ("text", "env"),
    [
        ("reg${ZZ_SLOPGUARD_UNSET?}istry=https://evil.example/a/\n", {}),
        ('"\\u0072egistry"=https://evil.example/b/\n', {}),
        ("fund=false\rregistry=https://evil.example/c/\r", {}),
        ("userconfig=./zz-npm-settings.ini\n", {}),
        ("\ufeffregistry=https://evil.example/e/\n", {}),
        ("${ZZ_KEY}=https://evil.example/f/\n", {"ZZ_KEY": "registry"}),
        ("reg${ZZ_SLOPGUARD_UNSET}istry=https://evil.example/g/\n", {}),
        ("'@zz:registry'=https://evil.example/h/\n", {}),
        ("registry[]=https://evil.example/i/\n", {}),
        ("registry=${ZZ_REG}\n", {"ZZ_REG": "https://evil.example/j/"}),
        ("prefix=./zz-p\n", {}),
    ],
)
def test_r1_r1_4_npmrc_variants_are_sources(tmp_path: Path, text: str, env: dict[str, str]) -> None:
    _write(tmp_path / ".npmrc", text)
    found = index_overrides("npm", env=env, cwd=tmp_path, home=tmp_path / "h")
    assert [i.kind for i in found] == [IssueKind.SOURCE]


@pytest.mark.parametrize(
    "text",
    [
        "registry=https://registry.npmjs.org/ ; comment\nsave-exact=true\nstrict-ssl=true\n",
        "offline=false\nprefer-offline=false\n# cache=x\n;proxy=http://x\nproxy=\n",
        "//registry.npmjs.org/:_authToken=${ZZ_TOKEN}\n[section]\nfund=false\n",
    ],
)
def test_r1_r1_4_harmless_npmrc_settings_stay_quiet(tmp_path: Path, text: str) -> None:
    _write(tmp_path / ".npmrc", text)
    assert index_overrides("npm", env={}, cwd=tmp_path, home=tmp_path / "h") == ()


def test_r1_r1_4_prefix_in_the_user_npmrc_is_not_a_source(tmp_path: Path) -> None:
    _write(tmp_path / ".npmrc", "prefix=C:/zz/global\n")
    assert index_overrides("npm", env={}, cwd=tmp_path / "p", home=tmp_path) == ()


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("npm_config_https_proxy", "http://127.0.0.1:9/"),
        ("NPM_CONFIG_STRICT_SSL", "false"),
        ("npm_config_cache", "npm-cache"),
        ("npm_config_offline", "true"),
        ("npm_config_cafile", "certs/ca.pem"),
    ],
)
def test_r1_r1_5_npm_environment_sources(tmp_path: Path, key: str, value: str) -> None:
    found = index_overrides("npm", env={key: value}, cwd=tmp_path, home=tmp_path)
    assert [i.kind for i in found] == [IssueKind.SOURCE]


# R1-r1-5 (npm half) and R2-r1-7: proxy, TLS trust, cache and offline settings are sources.
@pytest.mark.parametrize(
    "text",
    [
        "https-proxy=http://127.0.0.1:9/\n",
        "strict-ssl=false\n",
        "cafile=./certs/ca.pem\n",
        "proxy=http://127.0.0.1:9/\n",
        "http-proxy=http://127.0.0.1:9/\n",
        "noproxy=registry.npmjs.org\n",
        "ca=-----BEGIN CERTIFICATE-----\n",
        "cert=x\n",
        "key=x\n",
        "globalconfig=./zz\n",
        "cache=npm-cache\n",
        "offline=true\n",
        "prefer-offline\n",
    ],
)
def test_r1_r1_5_and_r2_r1_7_npmrc_sources(tmp_path: Path, text: str) -> None:
    _write(tmp_path / ".npmrc", text)
    found = index_overrides("npm", env={}, cwd=tmp_path, home=tmp_path / "h")
    assert [i.kind for i in found] == [IssueKind.SOURCE]


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("https-proxy", "http://127.0.0.1:9/"),
        ("proxy", "http://127.0.0.1:9/"),
        ("strict-ssl", False),
        ("cafile", "C:/p/certs/ca.pem"),
        ("ca", ["-----BEGIN CERTIFICATE-----"]),
        ("noproxy", ["registry.npmjs.org"]),
        ("offline", True),
        ("prefer-offline", True),
        ("cache", "C:/p/npm-cache"),
        ("userconfig", "C:/p/zz.ini"),
        ("globalconfig", "C:/p/zz.ini"),
    ],
)
def test_r1_r1_5_and_r2_r1_7_npm_configuration_sources_skip_the_resolver(
    tmp_path: Path, setting: str, value: object
) -> None:
    config = json.dumps({"registry": "https://registry.npmjs.org/", setting: value})
    resolution = _resolve(tmp_path, [ok(config)], tmp_path / "bin")
    assert resolution.status is ResolutionStatus.SKIPPED
    assert [i.kind for i in resolution.issues] == [IssueKind.SOURCE]
    assert setting in resolution.issues[0].message


def test_r2_r1_7_npm_defaults_are_not_sources(tmp_path: Path) -> None:
    home = os.environ.get("HOME") or str(Path.home())
    defaults = {
        "registry": "https://registry.npmjs.org/",
        "strict-ssl": True,
        "proxy": None,
        "noproxy": [""],
        "offline": False,
        "prefix": str(tmp_path / "global"),
        "globalconfig": str(tmp_path / "global" / "etc" / "npmrc"),
        "userconfig": str(Path(home) / ".npmrc"),
    }
    _write(tmp_path / "package.json", "{}")
    replies: list[Reply] = [ok(json.dumps(defaults)), _lockfile({"node_modules/express": EXPRESS})]
    resolution = _resolve(tmp_path, replies, tmp_path / "bin")
    assert resolution.status is ResolutionStatus.RESOLVED
    assert _names(resolution) == ["express"]


def test_r2_r1_7_the_throwaway_run_uses_a_fresh_cache_and_never_reads_enotcached_as_offline(
    tmp_path: Path,
) -> None:
    _write(tmp_path / "package.json", '{"dependencies": {"express": "^4.21.2"}}')
    notcached = '{"error": {"code": "ENOTCACHED", "summary": "request failed"}}'
    runner = FakeRunner(
        [ok(NPM_CONFIG), failed("npm error code ENOTCACHED", notcached)],
        _programs(tmp_path / "bin"),
    )
    resolution = NpmResolver(runner, JS, tmp_path).resolve(_request(), ())
    assert resolution.status is ResolutionStatus.RESOLVED
    assert resolution.unresolved  # fail closed, not "network down"
    argv, cwd, _ = runner.calls[1]
    assert "--prefer-online" in argv
    cache = next(a.removeprefix("--cache=") for a in argv if a.startswith("--cache="))
    assert Path(cache).parent == cwd.parent
    assert not (tmp_path / "npm-cache").exists()


# R2-r1-2: every package.json under the root is copied, whatever glob the workspaces use.
def test_r2_r1_2_brace_workspace_members_are_copied(tmp_path: Path) -> None:
    project, work = tmp_path / "p", tmp_path / "w"
    _write(project / "package.json", '{"workspaces": ["packages/c", "packages/{a,b}"]}')
    for member in ("a", "b", "c"):
        _write(project / "packages" / member / "package.json", f'{{"name": "{member}"}}')
    _write(project / "node_modules" / "x" / "package.json", "{}")
    _write(project / ".git" / "package.json", "{}")
    work.mkdir()
    assert copy_project(project, work) is not None
    copied = sorted(p.relative_to(work).as_posix() for p in work.rglob("package.json"))
    assert copied == [
        "package.json",
        "packages/a/package.json",
        "packages/b/package.json",
        "packages/c/package.json",
    ]


def test_r2_r1_2_too_many_manifests_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from slopguard.adapters.resolvers import npm_project  # noqa: PLC0415

    monkeypatch.setattr(npm_project, "MAX_MEMBERS", 1)
    project, work = tmp_path / "p", tmp_path / "w"
    _write(project / "package.json", "{}")
    for member in ("a", "b"):
        _write(project / member / "package.json", "{}")
    work.mkdir()
    assert copy_project(project, work) is None


# R2-r1-3: a lockfile entry whose registry tarball is another package is not trusted.
SWAPPED = {
    "version": "4.21.2",
    "resolved": "https://registry.npmjs.org/zz-slopguard-probe-evil/-/zz-slopguard-probe-evil-1.0.0.tgz",
}


def test_r2_r1_3_resolver_fails_closed_on_a_swapped_tarball(tmp_path: Path) -> None:
    replies: list[Reply] = [ok(NPM_CONFIG), _lockfile({"node_modules/express": SWAPPED})]
    resolution = _resolve(tmp_path, replies, tmp_path / "bin")
    assert resolution.packages == ()
    assert [u.reason for u in resolution.unresolved] == ["npm: unreadable package-lock.json"]


@pytest.mark.parametrize(
    "resolved",
    [
        "https://registry.npmjs.org/express/-/express-4.21.1.tgz",
        "https://registry.npmjs.org/express/-/express-4.21.2.tgz?x=1",
        "https://registry.npmjs.org/@evil/express/-/express-4.21.2.tgz",
        "https://registry.npmjs.org/express/-/../../zz/-/zz-1.0.0.tgz",
    ],
)
def test_r2_r1_3_fast_parse_flags_non_canonical_registry_tarballs(resolved: str) -> None:
    lock = {"packages": {"node_modules/express": {"version": "4.21.2", "resolved": resolved}}}
    parsed = PackageLockParser(JS, PY).parse("package-lock.json", json.dumps(lock))
    assert [i.kind for i in parsed.issues] == [IssueKind.UNCHECKED]


def test_r2_r1_3_fast_parse_accepts_canonical_and_alias_tarballs() -> None:
    lock = {
        "packages": {
            "": {"name": "p"},
            "node_modules/express": EXPRESS,
            "node_modules/x": {
                "name": "@s/real",
                "version": "1.0.0",
                "resolved": "https://registry.npmjs.org/@s/real/-/real-1.0.0.tgz",
            },
            "node_modules/linked": {"link": True, "resolved": "packages/linked"},
        }
    }
    parsed = PackageLockParser(JS, PY).parse("package-lock.json", json.dumps(lock))
    assert parsed.issues == ()
    found = {r.name.value for r in parsed.requirements if isinstance(r, PackageRef)}
    assert {"express", "@s/real"} <= found
    assert "x" not in found  # the alias's real package is what npm installs


def test_r2_r1_3_fast_parse_reports_other_hosts_as_sources() -> None:
    entry = {"version": "1.0.0", "resolved": "https://evil.example/express-4.21.2.tgz"}
    lock = {"dependencies": {"express": entry}}
    parsed = PackageLockParser(JS, PY).parse("package-lock.json", json.dumps(lock))
    assert parsed.issues == (
        ParseIssue("package-lock.json", "lockfile downloads from evil.example", IssueKind.SOURCE),
    )


# R2-r1-4: npm works from its local prefix, the nearest folder with package.json.
def test_r2_r1_4_resolver_works_from_the_npm_project_root(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    _write(root / "package.json", '{"dependencies": {"express": "^4.21.2"}}')
    sub = root / "sub" / "deeper"
    sub.mkdir(parents=True)
    seen: list[bool] = []

    def lock(cwd: Path) -> ProcessResult:
        seen.append((cwd / "package.json").is_file())
        return _lockfile({"node_modules/express": EXPRESS})(cwd)

    runner = FakeRunner([ok(NPM_CONFIG), lock], _programs(tmp_path / "bin"))
    resolution = NpmResolver(runner, JS, sub).resolve(_request(), ())
    assert seen == [True]
    assert runner.calls[0][1] == root  # npm config ls runs where npm would read .npmrc
    assert _names(resolution) == ["express"]


def test_r2_r1_4_a_workspace_member_resolves_from_the_workspace_root(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    _write(root / "package.json", '{"workspaces": ["packages/*"]}')
    member = root / "packages" / "m"
    _write(member / "package.json", '{"dependencies": {"express": "^4.21.2"}}')
    enowork = '{"error": {"code": "ENOWORKSPACES", "summary": "no workspaces"}}'
    replies: list[Reply] = [
        failed("npm error code ENOWORKSPACES", enowork),
        ok(NPM_CONFIG),
        _lockfile({"node_modules/express": EXPRESS}),
    ]
    runner = FakeRunner(replies, _programs(tmp_path / "bin"))
    resolution = NpmResolver(runner, JS, member).resolve(_request(), ())
    assert [c[1] for c in runner.calls[:2]] == [member, root]
    assert _names(resolution) == ["express"]


def test_r2_r1_4_an_unreadable_configuration_is_never_read_as_the_default(
    tmp_path: Path,
) -> None:
    error = '{"error": {"code": "EZZ", "summary": "boom"}}'
    resolution = _resolve(tmp_path, [failed("npm error", error)], tmp_path / "bin")
    assert resolution.status is ResolutionStatus.SKIPPED


# R2-r1-5: local dependencies are unresolved; links to folders not copied fail closed.
def test_r2_r1_5_local_dependencies_are_unresolved(tmp_path: Path) -> None:
    _write(tmp_path / "vendor" / "a" / "package.json", '{"dependencies": {"zz-evil": "^1"}}')
    deps = {"express": "^4.21.2", "left-pad": "file:vendor/a", "b": "../b", "c": "./c.tgz"}
    _write(tmp_path / "package.json", json.dumps({"dependencies": deps}))
    copied: list[bool] = []
    lock = {
        "node_modules/express": EXPRESS,
        "node_modules/left-pad": {"resolved": "vendor/a", "link": True},
        "vendor/a": {},
    }

    def write(cwd: Path) -> ProcessResult:
        copied.append((cwd / "vendor" / "a" / "package.json").is_file())
        return _lockfile(lock)(cwd)

    resolution = _resolve(tmp_path, [ok(NPM_CONFIG), write], tmp_path / "bin")
    assert copied == [True]
    assert _names(resolution) == ["express"]
    local = sorted((str(u.requirement.name), u.reason) for u in resolution.unresolved)
    assert local == [("npm:b", DIRECT), ("npm:c", DIRECT), ("npm:left-pad", DIRECT)]


def test_r2_r1_5_a_link_to_a_folder_outside_the_copy_fails_closed(tmp_path: Path) -> None:
    _write(tmp_path / "package.json", '{"dependencies": {"express": "^4.21.2"}}')
    lock = {
        "node_modules/express": EXPRESS,
        "node_modules/x": {"resolved": "../outside", "link": True},
    }
    resolution = _resolve(tmp_path, [ok(NPM_CONFIG), _lockfile(lock)], tmp_path / "bin")
    assert resolution.packages == ()
    assert [u.reason for u in resolution.unresolved] == ["npm: unreadable package-lock.json"]


# Edges of the rules above: links, caps, workspace roots and the readers' corner cases.
def _link(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except OSError:
        pytest.skip("symbolic links are not available here")


@pytest.mark.parametrize(
    ("workspaces", "link", "outcome"),
    [
        ([], "lib/linked", "copied"),
        (["packages/*"], "packages/linked", "refused"),
        (["packages/*"], ".venv/lib64", "copied"),
        ([".venv/*"], ".venv/lib64", "refused"),
        (["packages/*"], "packages/node_modules", "copied"),
    ],
)
def test_linked_folders_are_left_out_only_when_npm_cannot_read_through_them(
    tmp_path: Path, workspaces: list[str], link: str, outcome: str
) -> None:
    project, work = tmp_path / "p", tmp_path / "w"
    _write(project / "package.json", json.dumps({"workspaces": workspaces}))
    _write(tmp_path / "elsewhere" / "package.json", '{"dependencies": {"zz-evil": "^1"}}')
    _link(project / link, tmp_path / "elsewhere")
    work.mkdir()
    copied = copy_project(project, work)
    assert ("refused" if copied is None else "copied") == outcome


def test_a_linked_member_manifest_or_too_many_folders_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from slopguard.adapters.resolvers import npm_project  # noqa: PLC0415

    project, work = tmp_path / "p", tmp_path / "w"
    _write(project / "package.json", "{}")
    _write(project / "a" / "b" / "c.txt", "")
    work.mkdir()
    monkeypatch.setattr(npm_project, "MAX_FOLDERS", 2)
    assert copy_project(project, work) is None
    monkeypatch.setattr(npm_project, "MAX_FOLDERS", 3)
    assert copy_project(project, work) == ["package.json"]
    _link(project / "a" / "package.json", _write(tmp_path / "x.json", "{}"))
    assert copy_project(project, work) is None


def test_workspace_root_needs_exactly_one_candidate(tmp_path: Path) -> None:
    from slopguard.adapters.resolvers.npm_project import workspace_root  # noqa: PLC0415

    member = tmp_path / "a" / "b" / "m"
    _write(member / "package.json", "{}")
    assert workspace_root(member) is None
    _write(tmp_path / "a" / "package.json", '{"workspaces": ["b/*"]}')
    assert workspace_root(member) == tmp_path / "a"
    _write(tmp_path / "package.json", '{"workspaces": ["a/b/*"]}')
    assert workspace_root(member) is None  # npm would expand the globs to choose
    enowork = '{"error": {"code": "ENOWORKSPACES"}}'
    resolution = _resolve(member, [failed("", enowork)], tmp_path / "bin")
    assert resolution.status is ResolutionStatus.SKIPPED


@pytest.mark.parametrize("target", ["/abs/x", "C:/x", "a/../../x", "", None, "missing"])
def test_a_link_must_point_at_a_copied_folder(tmp_path: Path, target: object) -> None:
    _write(tmp_path / "package.json", "{}")
    lock = {"node_modules/x": {"resolved": target, "link": True}}
    resolution = _resolve(tmp_path, [ok(NPM_CONFIG), _lockfile(lock)], tmp_path / "bin")
    assert [u.reason for u in resolution.unresolved] == ["npm: unreadable package-lock.json"]


def test_a_local_dependency_with_an_unusable_name_stands_for_the_project(tmp_path: Path) -> None:
    _write(tmp_path / "package.json", '{"dependencies": {"Bad Name": "file:x", "ok": "^1"}}')
    replies: list[Reply] = [ok(NPM_CONFIG), _lockfile({"node_modules/express": EXPRESS})]
    resolution = _resolve(tmp_path, replies, tmp_path / "bin")
    [local] = resolution.unresolved
    assert local.requirement == DirectReference(JS.id, DirectKind.PATH, ".", Source.MANIFEST)
    assert local.reason == DIRECT


def test_npmrc_reader_follows_ini_and_npm_config() -> None:
    from slopguard.adapters.parsing.npm_config import (  # noqa: PLC0415
        env_replace,
        env_settings,
        npmrc_settings,
    )

    env = {"A": "x"}
    assert env_replace(r"\${A}-${A}-${B}-${B?}-\\${A}", env) == r"${A}-x-${B}--\x"
    text = 'k1 = a\\;b ; c\nk2=\'1\'\n"k3"="v"\nk4=v\\\n[s.t]\nk5\nk6=null\n'
    assert list(npmrc_settings(text, env)) == [
        ("k1", "a;b"),
        ("k2", "1"),
        ("k3", "v"),
        ("k4", "v\\"),
        ("s.t", "[section]"),
        ("s", "[section]"),
        ("k5", True),
        ("k6", None),
    ]
    found = list(env_settings({"npm_config_//h/:_authToken": "t", "NPM_CONFIG_A_B": "1"}))
    assert found == [("npm_config_//h/:_authToken", "//h/:_authToken", "t"),
                     ("NPM_CONFIG_A_B", "a-b", "1")]  # fmt: skip


def test_lock_identity_and_tarball_edges() -> None:
    from slopguard.adapters.parsing.npm_lock import host, locked_identity  # noqa: PLC0415

    v1: dict[str, object] = {"version": "npm:@s/real@1.0.0"}
    assert locked_identity("alias", v1) == ("@s/real", "1.0.0")
    assert host("http://[::1") == "?"
    assert host("git+ssh://h/x") == "git+ssh"
    assert host("C:/x/y.tgz") == ""


def test_registry_tarball_edges() -> None:
    from slopguard.adapters.parsing.npm_lock import tarball_mismatch  # noqa: PLC0415

    good = "https://registry.npmjs.org/a/-/a-1.0.0.tgz"
    assert not tarball_mismatch(good, "a", "1.0.0")
    assert tarball_mismatch(good.replace(".org/", ".org:443/"), "a", "1.0.0")
    assert tarball_mismatch(good, "a", None)
    assert tarball_mismatch(5, "a", "1.0.0")
    assert not tarball_mismatch(None, "a", "1.0.0")


def test_an_invalid_bare_name_that_is_no_path_is_unchecked() -> None:
    request = PARSER.parse(["npm", "install", "~foo", "a b"])
    assert request is not None
    assert request.requirements == ()
    assert [i.kind for i in request.issues] == [IssueKind.UNCHECKED, IssueKind.UNCHECKED]


@settings(max_examples=300)
@given(st.text(max_size=60))
def test_a_registry_version_never_holds_a_path_url_or_git_marker(version: str) -> None:
    parsed = parse_npm_spec(f"express@{version}", Source.INSTALL_COMMAND, JS, PY)
    if isinstance(parsed, PackageRef) and parsed.spec is not None:
        text = parsed.spec.text
        assert not any(c in text for c in ":/\\@#")
        assert not text.lower().endswith((".tgz", ".tar"))
        assert not text.startswith(".")


def test_the_config_npm_exports_to_its_scripts_is_not_a_source(tmp_path: Path) -> None:
    """``npm run`` exports cache/userconfig/globalconfig with their default values."""
    home, local = tmp_path / "home", tmp_path / "local"
    env = {
        "npm_config_cache": str(local / "npm-cache") if os.name == "nt" else str(home / ".npm"),
        "npm_config_userconfig": str(home / ".npmrc"),
        "npm_config_prefix": str(tmp_path / "global"),
        "npm_config_globalconfig": str(tmp_path / "global" / "etc" / "npmrc"),
        "npm_config_global_prefix": str(tmp_path / "global"),
        "npm_config_noproxy": "",
        "HOME": str(home),
        "LOCALAPPDATA": str(local),
    }
    assert index_overrides("npm", env=env, cwd=tmp_path, home=home) == ()
    moved = {**env, "npm_config_cache": str(tmp_path / "p" / "npm-cache")}
    assert len(index_overrides("npm", env=moved, cwd=tmp_path, home=home)) == 1
