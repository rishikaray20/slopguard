"""Bypass review round 1 (npm): specs, .npmrc, lockfiles and the throwaway copy.

Each test reproduces one confirmed finding (R1-r1-1, R1-r1-4, R1-r1-5, R2-r1-2, R2-r1-3,
R2-r1-4, R2-r1-5, R2-r1-7); npm's behaviour is recorded in docs/verification/resolvers.md.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import pytest
from check_world import fake_open_check_service
from hypothesis import given, settings
from hypothesis import strategies as st
from resolver_support import FakeRunner, Reply, ok

import slopguard.bootstrap.cli as composition
from slopguard.adapters.commands.npm_command import NpmCommandParser
from slopguard.adapters.manifests.javascript import PackageJsonParser
from slopguard.adapters.parsing.npm_spec import parse_npm_spec
from slopguard.adapters.resolvers.npm import NpmResolver
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.package import DirectKind, DirectReference, PackageRef, Source
from slopguard.interfaces import cli
from slopguard.ports.parsing import InstallRequest, IssueKind
from slopguard.ports.resolving import ProcessResult, Resolution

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


# Edges of the rules above: links, caps, workspace roots and the readers' corner cases.
def _link(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except OSError:
        pytest.skip("symbolic links are not available here")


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
