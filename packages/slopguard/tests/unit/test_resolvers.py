"""R2: resolver adapters, driven by recorded tool output (docs/verification/fixtures/resolvers/)."""

import json
import os
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from resolver_support import FakeRunner, Reply, failed, inspected, ok, would_install

from slopguard.adapters.resolvers.common import DIRECT, NEEDS_BUILD, origin
from slopguard.adapters.resolvers.npm import NpmResolver
from slopguard.adapters.resolvers.pip import FLAGS as PIP_FLAGS
from slopguard.adapters.resolvers.pip import PipResolver
from slopguard.adapters.resolvers.uv import UvResolver
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.package import (
    DirectKind,
    DirectReference,
    PackageRef,
    Requirement,
    Source,
    VersionSpec,
)
from slopguard.ports.parsing import InstallRequest, IssueKind
from slopguard.ports.resolving import ProcessResult, Resolution, ResolutionStatus

FIXTURES = Path(__file__).parents[4] / "docs" / "verification" / "fixtures" / "resolvers"
PY, JS = PyPIEcosystem(), NpmEcosystem()
PIP_REPORT = (FIXTURES / "pip_report_idna.json").read_text(encoding="utf-8")
PIP_MISSING = (
    "ERROR: Could not find a version that satisfies the requirement zz-slopguard-probe-404 "
    "(from versions: none)\nERROR: No matching distribution found for zz-slopguard-probe-404\n"
)  # pip-25.3_double-dash_and_missing_probe.txt
UV_MISSING = (
    "error: No solution found when resolving dependencies\n  cause: Because "
    "zz-slopguard-probe-404 was not found in the package registry and you require "
    "zz-slopguard-probe-404, we can conclude that your requirements are unsatisfiable.\n"
)  # uv-0.13.16_compile_probes.txt
NPM_404 = (
    "npm error code E404\nnpm error 404 Not Found - GET "
    "https://registry.npmjs.org/zz-slopguard-probe-404 - Not found\n"
)  # npm_notfound_lock_only.txt
NPM_CONFIG = '{"registry": "https://registry.npmjs.org/", "replace-registry-host": "npmjs"}'
PROBES = (FIXTURES / "bypass_round2_probes.txt").read_text(encoding="utf-8")


def probe(section: str, stream: str = "stderr") -> str:
    """Return the output recorded under ``## <section>.`` in bypass_round2_probes.txt."""
    block = PROBES.split(f"\n## {section}. ", 1)[1].split("\n## ", 1)[0]
    return block.split(f"{stream}:\n", 1)[1].split("\n\nstderr:\n", 1)[0]


def ref(ecosystem: PyPIEcosystem | NpmEcosystem, name: str, spec: str | None = None) -> PackageRef:
    version = VersionSpec(spec) if spec else None
    return PackageRef(ecosystem.name(name), version, Source.INSTALL_COMMAND)


def request(tool: str, *requirements: Requirement, project: bool = False) -> InstallRequest:
    ecosystem = JS.id if tool in {"npm", "npx"} else PY.id
    manifests = ("package.json",) if project else ()
    return InstallRequest(tool, ecosystem, requirements, (), (), optional_manifests=manifests)


def names(resolution: Resolution) -> list[str]:
    return sorted(p.ref.name.value for p in resolution.packages)


def unresolved(resolution: Resolution) -> list[tuple[str, str]]:
    return [
        (u.requirement.name.value if u.requirement.name else "?", u.reason)
        for u in resolution.unresolved
    ]


PIP = {"pip": "/bin/pip"}


def pip_resolve(runner: FakeRunner, *requirements: Requirement) -> Resolution:
    return PipResolver(runner, PY).resolve(request("pip", *requirements), requirements)


def test_pip_resolves_names_only_with_wheels_and_a_report() -> None:
    runner = FakeRunner([ok(), ok(PIP_REPORT), inspected()], PIP)
    resolution = pip_resolve(runner, ref(PY, "idna", ">=3"))
    assert resolution.status is ResolutionStatus.RESOLVED
    assert names(resolution) == ["idna"]
    assert resolution.packages[0].ref.spec == VersionSpec("==3.22")
    assert resolution.packages[0].origin == "files.pythonhosted.org"
    config, resolve, inspect = runner.calls
    assert config[0] == ["/bin/pip", "config", "list"]
    assert inspect[0][:2] == ["/bin/pip", "inspect"]
    assert resolve[0] == ["/bin/pip", *PIP_FLAGS, "--", "idna>=3"]
    assert {"--only-binary", ":all:", "--dry-run", "--ignore-installed"} <= set(resolve[0])


def test_pip_skips_when_its_configuration_names_an_index() -> None:
    config = ":env:.extra-index-url='https://example.invalid/extra'\nglobal.timeout='5'\n"
    resolution = pip_resolve(FakeRunner([ok(config)], PIP), ref(PY, "idna"))
    assert resolution.status is ResolutionStatus.SKIPPED
    assert [i.kind for i in resolution.issues] == [IssueKind.SOURCE]
    assert "extra-index-url" in resolution.issues[0].message


def test_pip_never_resolves_direct_references_and_retries_without_missing_names() -> None:
    direct = DirectReference(
        PY.id, DirectKind.VCS, "git+https://example.invalid/x.git", Source.MANIFEST
    )
    runner = FakeRunner([ok(), failed(PIP_MISSING), ok(PIP_REPORT), inspected()], PIP)
    resolution = pip_resolve(runner, ref(PY, "zz-slopguard-probe-404"), ref(PY, "idna"), direct)
    assert names(resolution) == ["idna"]
    assert unresolved(resolution) == [("?", DIRECT), ("zz-slopguard-probe-404", NEEDS_BUILD)]
    assert runner.calls[2][0][-2:] == ["--", "idna"]
    assert all("git+" not in " ".join(call[0]) for call in runner.calls)


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        (failed("ERROR: ResolutionImpossible: conflicting dependencies"), "pip: ERROR"),
        (ok("not json"), "pip: unreadable --report output"),
        (ok('{"version": "2", "install": []}'), "pip: unreadable --report output"),
        (ProcessResult(0, PIP_REPORT, "", truncated=True), "pip: "),
    ],
)
def test_pip_failures_leave_every_requirement_unresolved(
    reply: ProcessResult, expected: str
) -> None:
    resolution = pip_resolve(FakeRunner([ok(), reply], PIP), ref(PY, "idna"))
    assert resolution.status is ResolutionStatus.RESOLVED
    assert resolution.packages == ()
    assert unresolved(resolution)[0][1].startswith(expected)


def test_pip_rejects_direct_urls_in_the_report_and_flags_other_hosts() -> None:
    report = json.loads(PIP_REPORT)
    report["install"][0]["is_direct"] = True
    direct = pip_resolve(FakeRunner([ok(), ok(json.dumps(report))], PIP), ref(PY, "idna"))
    assert direct.packages == ()
    report["install"][0]["is_direct"] = False
    report["install"][0]["download_info"]["url"] = "https://mirror.example.invalid/idna.whl?sig=x"
    replies: list[Reply] = [ok(), ok(json.dumps(report)), inspected()]
    mirrored = pip_resolve(FakeRunner(replies, PIP), ref(PY, "idna"))
    assert [i.message for i in mirrored.issues] == [
        "pip would download from mirror.example.invalid"
    ]


@pytest.mark.parametrize(
    "reply",
    [
        failed(probe("N1")),  # urllib3's retry warnings, then "No matching distribution"
        ProcessResult(-1, "", "timed out", timed_out=True),
    ],
)
def test_pip_without_network_falls_back_to_parse_only(reply: ProcessResult) -> None:
    resolution = pip_resolve(FakeRunner([ok(), reply], PIP), ref(PY, "idna"))
    assert resolution.status is ResolutionStatus.SKIPPED
    assert "could not reach" in resolution.notice


def test_pip_without_retry_warnings_shows_no_network_and_fails_closed() -> None:
    """``retries = 0`` leaves pip's failure without a sign of the network (probe N1b)."""
    named = ref(PY, "zz-slopguard-probe-a")
    resolution = pip_resolve(FakeRunner([ok(), failed(probe("N1b"))], PIP), named)
    assert resolution.status is ResolutionStatus.RESOLVED
    assert unresolved(resolution) == [("zz-slopguard-probe-a", NEEDS_BUILD)]


@pytest.mark.parametrize("section", ["N2", "N3"])
def test_uv_without_network_falls_back_to_parse_only(section: str) -> None:
    runner = FakeRunner([ProcessResult(2, "", probe(section))], UV)
    named = (ref(PY, "idna"),)
    resolution = UvResolver(runner, PY).resolve(request("uv", *named), named)
    assert resolution.status is ResolutionStatus.SKIPPED


def test_resolvers_skip_when_the_tool_is_missing(tmp_path: Path) -> None:
    for resolver in (PipResolver(FakeRunner([]), PY), UvResolver(FakeRunner([]), PY)):
        assert resolver.resolve(request("uv"), ()).status is ResolutionStatus.SKIPPED
    npm = NpmResolver(FakeRunner([]), JS, tmp_path)
    assert "not on PATH" in npm.resolve(request("npm"), ()).notice


UV = {"uv": "/bin/uv"}


def test_uv_compiles_names_on_stdin_without_builds_or_configuration() -> None:
    runner = FakeRunner(
        [
            ok("anyio==4.16.0\nidna==3.22\ntyping-extensions==4.16.0 ; python_version < '3.13'\n"),
            would_install(),
        ],
        UV,
    )
    requirements = (ref(PY, "anyio", ">=4"),)
    resolution = UvResolver(runner, PY).resolve(request("uv", *requirements), requirements)
    assert names(resolution) == ["anyio", "idna", "typing-extensions"]
    argv, _, stdin = runner.calls[0]
    assert argv[1:] == [
        "pip",
        "compile",
        "--no-build",
        "--no-header",
        "--no-annotate",
        "--no-config",
        "-",
    ]
    assert stdin == "anyio>=4\n"


def test_uv_retries_without_missing_names_and_fails_closed_on_odd_output() -> None:
    runner = FakeRunner([failed(UV_MISSING), ok("idna==3.22\n"), would_install()], UV)
    requirements = (ref(PY, "zz-slopguard-probe-404"), ref(PY, "idna"))
    resolution = UvResolver(runner, PY).resolve(request("uv", *requirements), requirements)
    assert names(resolution) == ["idna"]
    assert unresolved(resolution) == [("zz-slopguard-probe-404", NEEDS_BUILD)]
    odd = FakeRunner([ok("-e file:///tmp/x\n")], UV)
    assert unresolved(UvResolver(odd, PY).resolve(request("uv"), requirements[1:]))[0][0] == "idna"


def _npm_programs(tmp_path: Path) -> dict[str, str]:
    cli = tmp_path / "nodejs" / "node_modules" / "npm" / "bin" / "npm-cli.js"
    cli.parent.mkdir(parents=True)
    cli.write_text("// not run", encoding="utf-8")
    return {"npm": str(tmp_path / "nodejs" / "npm.cmd"), "node": str(tmp_path / "node.exe")}


def _lockfile(packages: Mapping[str, object]) -> Callable[[Path], ProcessResult]:
    def write(cwd: Path) -> ProcessResult:
        lock = {"lockfileVersion": 3, "packages": {"": {"name": "x"}, **packages}}
        (cwd / "package-lock.json").write_text(json.dumps(lock), encoding="utf-8")
        return ok('{"added": 0}')

    return write


LOCK = {
    "node_modules/express": {
        "version": "4.21.2",
        "resolved": "https://registry.npmjs.org/express/-/express-4.21.2.tgz",
    },
    "node_modules/express/node_modules/ms": {
        "version": "2.0.0",
        "resolved": "https://registry.npmjs.org/ms/-/ms-2.0.0.tgz",
    },
    "node_modules/alias": {
        "name": "real-package",
        "version": "1.0.0",
        "resolved": "https://registry.npmjs.org/real-package/-/real-package-1.0.0.tgz",
    },
    "node_modules/local": {"version": "1.0.0", "resolved": "file:../local"},
    "node_modules/member": {"link": True, "resolved": "packages/member"},
    "packages/member": {"name": "member", "version": "1.0.0"},
}


def test_npm_locks_in_a_throwaway_copy_and_reads_every_package(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "package.json").write_text(
        '{"name": "p", "workspaces": ["packages/*"]}', encoding="utf-8"
    )
    (project / "packages" / "member").mkdir(parents=True)
    (project / "packages" / "member" / "package.json").write_text(
        '{"name": "member"}', encoding="utf-8"
    )
    before = sorted(p.relative_to(project).as_posix() for p in project.rglob("*"))
    runner = FakeRunner([ok(NPM_CONFIG), _lockfile(LOCK)], _npm_programs(tmp_path))
    named = (ref(JS, "express", "4"),)
    resolution = NpmResolver(runner, JS, project).resolve(
        request("npm", *named, project=True), named
    )
    assert names(resolution) == ["express", "ms", "real-package"]
    argv, cwd, _ = runner.calls[1]
    assert cwd != project
    assert {"--package-lock-only", "--ignore-scripts", "--allow-git=none"} <= set(argv)
    assert argv[-2:] == ["--", "express@4"]
    assert before == sorted(p.relative_to(project).as_posix() for p in project.rglob("*"))
    if os.name == "nt":  # npm.cmd would go through cmd.exe: node runs npm-cli.js instead
        assert argv[:2] == [
            str(tmp_path / "node.exe"),
            str(
                Path(runner.programs["npm"]).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
            ),
        ]


def test_npm_skips_custom_registries_and_unreadable_configuration(tmp_path: Path) -> None:
    scoped = '{"registry": "https://registry.npmjs.org/", "@zzprobe:registry": "https://example.invalid/"}'
    for config, issues in ((scoped, ["npm configuration sets @zzprobe:registry"]), ("oops", [])):
        runner = FakeRunner([ok(config)], _npm_programs(tmp_path / config[:4].strip('{"')))
        resolution = NpmResolver(runner, JS, tmp_path).resolve(request("npm"), ())
        assert resolution.status is ResolutionStatus.SKIPPED
        assert [i.message for i in resolution.issues] == issues


def test_npm_not_found_names_are_unresolved_and_the_rest_resolve(tmp_path: Path) -> None:
    lock = {
        "node_modules/ms": {
            "version": "2.1.3",
            "resolved": "https://registry.npmjs.org/ms/-/ms-2.1.3.tgz",
        }
    }
    replies: list[Reply] = [
        ok(NPM_CONFIG),
        failed(NPM_404, '{"error": {"code": "E404"}}'),
        _lockfile(lock),
    ]
    runner = FakeRunner(replies, _npm_programs(tmp_path))
    named = (ref(JS, "zz-slopguard-probe-404"), ref(JS, "ms"))
    resolution = NpmResolver(runner, JS, tmp_path).resolve(request("npx", *named), named)
    assert names(resolution) == ["ms"]
    assert unresolved(resolution) == [("zz-slopguard-probe-404", NEEDS_BUILD)]


@pytest.mark.parametrize(
    "reply",
    [
        failed("", '{"error": {"code": "ENOTFOUND"}}'),
        failed(probe("N4"), probe("N4", "stdout")),  # ECONNREFUSED, as --json prints it
        failed(probe("N4")),  # no JSON answer: npm's own "npm error code" line
    ],
)
def test_npm_without_network_falls_back(tmp_path: Path, reply: ProcessResult) -> None:
    offline = FakeRunner([ok(NPM_CONFIG), reply], _npm_programs(tmp_path))
    named = (ref(JS, "ms"),)
    resolution = NpmResolver(offline, JS, tmp_path).resolve(request("npm", *named), named)
    assert resolution.status is ResolutionStatus.SKIPPED


def test_npm_git_dependencies_stay_unresolved(tmp_path: Path) -> None:
    named = (ref(JS, "ms"),)
    git = FakeRunner(
        [ok(NPM_CONFIG), failed("npm error code EALLOWGIT", '{"error": {"code": "EALLOWGIT"}}')],
        _npm_programs(tmp_path / "g"),
    )
    assert unresolved(NpmResolver(git, JS, tmp_path).resolve(request("npm", *named), named)) == [
        ("ms", "npm: npm error code EALLOWGIT")
    ]


def test_npm_refuses_to_copy_an_unsafe_project_and_fails_closed(tmp_path: Path) -> None:
    project = tmp_path / "p"
    project.mkdir()
    (project / "package.json").write_text('{"workspaces": ["../outside/*"]}', encoding="utf-8")
    runner = FakeRunner([ok(NPM_CONFIG)], _npm_programs(tmp_path))
    resolution = NpmResolver(runner, JS, project).resolve(request("npm", project=True), ())
    assert unresolved(resolution) == [("?", "npm: the project could not be copied")]
    assert len(runner.calls) == 1  # npm never ran on the unsafe copy


def _installed_project(project: Path, *entries: str) -> None:
    (project / "package.json").parent.mkdir(parents=True)
    (project / "package.json").write_text('{"dependencies": {"express": "^4"}}', encoding="utf-8")
    for entry in entries:
        (project / "node_modules" / entry).mkdir(parents=True)


@pytest.mark.parametrize(
    ("entries", "lockfile", "argv"),
    [
        (("express",), '{"lockfileVersion": 3, "packages": {}}', ()),  # npm builds from the lock
        (("express",), "{}", ("--package-lock",)),
        ((".bin", ".cache", "@scope/.retired"), None, ()),  # dot entries are not packages
    ],
)
def test_npm_resolves_when_node_modules_is_not_what_npm_builds_on(
    tmp_path: Path, entries: tuple[str, ...], lockfile: str | None, argv: tuple[str, ...]
) -> None:
    """Round 2 (R2-r2-2) fails closed only when npm would build on installed packages."""
    project = tmp_path / "p"
    _installed_project(project, *entries)
    if lockfile is not None:
        (project / "package-lock.json").write_text(lockfile, encoding="utf-8")
    hidden = project / "node_modules" / ".package-lock.json"
    hidden.write_text('{"lockfileVersion": 3, "packages": {}}', encoding="utf-8")
    express = {"node_modules/express": LOCK["node_modules/express"]}
    runner = FakeRunner([ok(NPM_CONFIG), _lockfile(express)], _npm_programs(tmp_path))
    install = replace(request("npm", project=True), resolver_options=argv)
    resolution = NpmResolver(runner, JS, project).resolve(install, ())
    assert names(resolution) == ["express"]


def test_a_failed_bare_install_is_unresolved_not_silently_clean(tmp_path: Path) -> None:
    git = '{"error": {"code": "EALLOWGIT"}}'
    runner = FakeRunner(
        [ok(NPM_CONFIG), failed("npm error code EALLOWGIT", git)], _npm_programs(tmp_path)
    )
    resolution = NpmResolver(runner, JS, tmp_path).resolve(request("npm"), ())
    assert resolution.status is ResolutionStatus.RESOLVED
    assert unresolved(resolution) == [("?", "npm: npm error code EALLOWGIT")]
    assert resolution.unresolved[0].requirement == DirectReference(
        JS.id, DirectKind.PATH, ".", Source.MANIFEST
    )


def test_origin_keeps_only_the_host() -> None:
    assert origin("https://release.example/a/b?sig=secret") == "release.example"
    assert origin("file:../local") == "file"
    assert origin("http://[bad") == ""
