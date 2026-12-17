"""Bypass review round 2, pip and uv: R2-r2-3 (dependencies from installed METADATA).

pip and ``uv pip install`` keep an installed distribution that satisfies a request and follow
the Requires-Dist of its installed METADATA. The resolvers resolved from registry metadata only,
so a dependency planted in the project's ``.venv`` was installed unchecked. Each test checks the
outcome decided in ADR 0008 amendment 4. Real resolvers run on a FakeRunner that records argv
and runs nothing; the installed environment is what ``pip inspect`` or uv's dry run reports.
"""

from collections.abc import Sequence
from pathlib import Path

import pytest
from check_world import fake_open_check_service
from resolver_support import FakeRunner, Reply, failed, inspected, ok, would_install

import slopguard.bootstrap.cli as composition
from slopguard.adapters.commands.pip_command import PipCommandParser
from slopguard.adapters.resolvers import installed
from slopguard.adapters.resolvers.pip import PipResolver
from slopguard.adapters.resolvers.uv import UvResolver
from slopguard.application.install import InstallResolution
from slopguard.bootstrap import resolving
from slopguard.domain.ecosystem import PyPIEcosystem
from slopguard.domain.package import PackageRef, Source, VersionSpec
from slopguard.interfaces import cli
from slopguard.ports.parsing import InstallRequest
from slopguard.ports.resolving import DependencyResolver, ProcessResult, Resolution

PY = PyPIEcosystem()
PIP, UV = {"pip": "/bin/pip", "pip3": "/bin/pip3"}, {"uv": "/bin/uv"}
REQUESTS_REPORT = (
    '{"version": "1", "install": [{"metadata": {"name": "requests", "version": "2.32.3"}, '
    '"download_info": {"url": "https://files.pythonhosted.org/requests.whl"}}, '
    '{"metadata": {"name": "urllib3", "version": "2.2.3"}, '
    '"download_info": {"url": "https://files.pythonhosted.org/urllib3.whl"}}]}'
)
NO_CONFIG = ok()


def ref(name: str, spec: str | None = None, extras: tuple[str, ...] = ()) -> PackageRef:
    version = VersionSpec(spec) if spec else None
    return PackageRef(PY.name(name), version, Source.INSTALL_COMMAND, extras)


def names(resolution: Resolution) -> list[str]:
    return sorted({p.ref.name.value for p in resolution.packages})


def unresolved(resolution: Resolution) -> dict[str, str]:
    return {
        (u.requirement.name.value if u.requirement.name else "?"): u.reason
        for u in resolution.unresolved
    }


def pip_resolve(
    *installed_dists: tuple[str, str, Sequence[str]],
    refs: Sequence[PackageRef] = (ref("requests"),),
    inspect: ProcessResult | None = None,
) -> tuple[Resolution, FakeRunner]:
    reply = inspect if inspect is not None else inspected(*installed_dists)
    runner = FakeRunner([NO_CONFIG, ok(REQUESTS_REPORT), reply], PIP)
    request = InstallRequest("pip", PY.id, tuple(refs))
    return PipResolver(runner, PY, Path("project")).resolve(request, refs), runner


# uv: the verifier's regression, then the dry run in the target environment.


def test_r2_r2_3_uv_sees_dependencies_declared_by_the_target_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    info = tmp_path / ".venv" / "Lib" / "site-packages" / "requests-2.32.3.dist-info"
    info.mkdir(parents=True)
    (tmp_path / ".venv" / "pyvenv.cfg").write_text("home = /usr/bin\n", encoding="utf-8")
    (info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: requests\nVersion: 2.32.3\nRequires-Dist: evil-pkg\n",
        encoding="utf-8",
    )
    (info / "RECORD").write_text("", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    named = (ref("requests"),)
    # what real uv 0.13.16 prints for this project (resolvers.md RS50)
    runner = FakeRunner([ok("requests==2.32.3\n"), would_install("evil-pkg==1.0")], UV)
    request = InstallRequest("uv", PY.id, named)
    resolution = UvResolver(runner, PY).resolve(request, named)
    assert "evil-pkg" in names(resolution) or resolution.unresolved
    argv, cwd, _ = runner.calls[1]
    assert argv[:6] == [
        "/bin/uv",
        "pip",
        "install",
        "--dry-run",
        "--no-build",
        "--no-require-hashes",
    ]
    assert argv[-2:] == ["--", "requests"]
    assert "--no-config" not in argv  # the project's own uv settings pick the environment
    assert cwd.resolve() == tmp_path.resolve()


def test_r2_r2_3_uv_dry_run_gets_the_commands_environment_options() -> None:
    request = PipCommandParser(PY).parse(
        ["uv", "--no-managed-python", "pip", "install", "--python", "3.11", "--system",
         "--target", "out", "--prerelease", "allow", "requests"]
    )  # fmt: skip
    assert request is not None
    assert request.environment_options == (
        "--no-managed-python", "--python=3.11", "--system", "--target=out",
    )  # fmt: skip
    runner = FakeRunner([ok("requests==2.32.3\n"), would_install()], UV)
    UvResolver(runner, PY, Path("project")).resolve(request, request.requirements)
    argv, cwd, _ = runner.calls[1]
    assert {"--python=3.11", "--system", "--target=out", "--prerelease=allow"} <= set(argv)
    assert cwd == Path("project")


def test_r2_r2_3_uv_add_resolves_a_lockfile_and_skips_the_environment() -> None:
    request = PipCommandParser(PY).parse(["uv", "add", "requests"])
    assert request is not None
    assert not request.follows_installed  # uv lock ignores installed metadata (RS51)
    runner = FakeRunner([ok("requests==2.32.3\n")], UV)
    UvResolver(runner, PY).resolve(request, request.requirements)
    assert len(runner.calls) == 1


@pytest.mark.parametrize(
    "stderr",
    [
        "Would install 2 packages\n + evil-pkg==1.0\n",  # count disagrees
        "Would install 1 package\n + evil-pkg @ https://example.invalid/e.whl\n",
        "Would install 1 package\n + evil-pkg==1.0\n ~ other==1.0\n",
        "Resolved 1 package in 1ms\n",  # neither a count nor "no changes"
        "",  # -q in the user's configuration hides everything
    ],
)
def test_r2_r2_3_uv_unreadable_dry_run_fails_closed(stderr: str) -> None:
    runner = FakeRunner([ok("requests==2.32.3\n"), ok(stderr=stderr)], UV)
    named = (ref("requests"),)
    resolution = UvResolver(runner, PY).resolve(InstallRequest("uv", PY.id, named), named)
    assert names(resolution) == ["requests"]  # still checked, and now unresolved
    assert "unreadable --dry-run output" in unresolved(resolution)["requests"]


def test_r2_r2_3_uv_dry_run_failure_fails_closed_and_no_network_falls_back() -> None:
    named = (ref("requests"),)
    request = InstallRequest("uv", PY.id, named)
    no_venv = failed("error: No virtual environment found; run `uv venv` to create one")
    runner = FakeRunner([ok("requests==2.32.3\n"), no_venv], UV)
    assert (
        "No virtual environment"
        in unresolved(UvResolver(runner, PY).resolve(request, named))["requests"]
    )
    offline = failed(
        "error: Failed to fetch: `https://pypi.org/simple/requests/`\n"
        "  Caused by: error sending request for url (https://pypi.org/simple/requests/)\n"
    )
    runner = FakeRunner([ok("requests==2.32.3\n"), offline], UV)
    resolution = UvResolver(runner, PY).resolve(request, named)
    assert "could not reach the registry" in resolution.notice


# pip: ``pip inspect`` of the target environment, walked with pip's rules.


def test_r2_r2_3_pip_follows_requirements_of_installed_distributions() -> None:
    resolution, runner = pip_resolve(
        ("requests", "2.32.3", ["evil-pkg", "urllib3<3,>=1.21.1"]),
        ("urllib3", "2.2.3", []),
    )
    assert "evil-pkg" in names(resolution)
    assert "the installed requests requires it" in unresolved(resolution)["evil-pkg"]
    argv, cwd, _ = runner.calls[2]
    assert argv == ["/bin/pip", *installed.INSPECT]
    assert cwd == Path("project")  # where the real command runs, not the empty work dir


def test_r2_r2_3_pip_checks_installed_packages_it_keeps_and_follows_them() -> None:
    resolution, _ = pip_resolve(
        ("requests", "2.25.1", ["chardet<5,>=3.0.2", "urllib3<1.27"]),
        ("urllib3", "1.26.20", []),
        ("chardet", "4.0.0", ["evil-pkg"]),
    )
    kept = {p.ref.name.value: p.ref.spec for p in resolution.packages}
    assert kept["chardet"] == VersionSpec("==4.0.0")
    assert set(unresolved(resolution)) == {"evil-pkg"}


def test_r2_r2_3_pip_extras_urls_and_pins_in_installed_metadata_are_unresolved() -> None:
    resolution, _ = pip_resolve(
        (
            "requests",
            "2.32.3",
            [
                'evil-extra; extra == "socks"',
                "urllib3 @ https://example.invalid/urllib3-1.0.tar.gz",
                "idna==1.0",
            ],
        ),
        ("urllib3", "2.2.3", []),
        ("idna", "3.10", []),
        refs=(ref("requests", extras=("SOCKS",)),),
    )
    found = unresolved(resolution)
    assert "evil-extra" in found
    assert "direct URL" in found["urllib3"]
    assert "version or with extras" in found["idna"]


BROTLI = 'brotli>=1.0.9; platform_python_implementation == "CPython" and extra == "brotli"'


def test_r2_r2_3_pip_consistent_environment_adds_nothing() -> None:
    """Ordinary environments: markers false here, extras not asked, specs all satisfied."""
    resolution, runner = pip_resolve(
        (
            "requests",
            "2.32.3",
            [
                "urllib3<3,>=1.21.1",
                'colorama; sys_platform == "win32"',
                'PySocks!=1.5.7,>=1.5.6; extra == "socks"',
                'chardet<6,>=3.0.2; extra == "use-chardet-on-py3"',
            ],
        ),
        ("urllib3", "2.2.3", [BROTLI]),
        ("unrelated", "1.0", ["missing-elsewhere"]),
    )
    assert names(resolution) == ["requests", "urllib3"]
    assert resolution.unresolved == ()
    assert runner.calls[2][0][1] == "inspect"  # the environment was asked


def test_r2_r2_3_pip_registry_version_can_satisfy_an_installed_requirement() -> None:
    resolution, runner = pip_resolve(("requests", "2.32.3", ["urllib3>=2"]))  # not installed
    assert names(resolution) == ["requests", "urllib3"]
    assert resolution.unresolved == ()
    assert runner.calls[2][0][1] == "inspect"


@pytest.mark.parametrize(
    "reply",
    [
        failed('ERROR: unknown command "inspect"'),
        ok("not json"),
        ok('{"version": "2", "installed": [], "environment": {}}'),
        ok('{"version": "1", "installed": [{"metadata": {"name": "requests"}}], '
           '"environment": {}}'),
        ProcessResult(0, '{"version": "1"}', "", truncated=True),
        ProcessResult(-1, "", "timed out", timed_out=True),
    ],
)  # fmt: skip
def test_r2_r2_3_pip_unreadable_inspect_fails_closed(reply: ProcessResult) -> None:
    resolution, _ = pip_resolve(inspect=reply)
    assert names(resolution) == ["requests", "urllib3"]  # still checked, and now unresolved
    assert "pip inspect of the target environment failed" in unresolved(resolution)["requests"]


def test_r2_r2_3_pip_unreadable_installed_requirement_is_unresolved() -> None:
    resolution, _ = pip_resolve(("requests", "2.32.3", ["urllib3 >>>> 1"]))
    assert "cannot read" in unresolved(resolution)["requests"]


def test_r2_r2_3_pip_walk_has_a_cap_that_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(installed, "MAX_VISITS", 2)
    chain = [(f"chain-{i}", "1.0", [f"chain-{i + 1}"]) for i in range(5)]
    resolution, _ = pip_resolve(("requests", "2.32.3", ["chain-0"]), *chain)
    assert names(resolution) == ["requests", "urllib3"]  # still checked, and now unresolved
    assert "could not be followed" in unresolved(resolution)["requests"]


@pytest.mark.parametrize(
    ("argv", "program"),
    [
        (["pip3", "install", "requests"], ["/bin/pip3"]),
        (["python", "-m", "pip", "install", "requests"], ["/bin/python", "-m", "pip"]),
    ],
)
def test_r2_r2_3_pip_runs_the_program_of_the_real_command(
    argv: list[str], program: list[str]
) -> None:
    request = PipCommandParser(PY).parse(argv)
    assert request is not None
    runner = FakeRunner(
        [NO_CONFIG, ok(REQUESTS_REPORT), inspected()], {**PIP, "python": "/bin/python"}
    )
    PipResolver(runner, PY).resolve(request, request.requirements)
    assert [call[0][: len(program)] for call in runner.calls] == [program] * 3


# End to end through the wrapper.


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


def _use(monkeypatch: pytest.MonkeyPatch, resolver: DependencyResolver) -> None:
    monkeypatch.setattr(resolving, "install_resolution", lambda _p: InstallResolution([resolver]))


REQUESTS_ONLY = REQUESTS_REPORT.replace(
    ', {"metadata": {"name": "urllib3", "version": "2.2.3"}, '
    '"download_info": {"url": "https://files.pythonhosted.org/urllib3.whl"}}',
    "",
)


def test_r2_r2_3_pip_install_with_planted_metadata_is_blocked(
    monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]], capsys: pytest.CaptureFixture[str]
) -> None:
    planted = inspected(("requests", "2.32.3", ["evil-pkg"]))
    _use(monkeypatch, PipResolver(FakeRunner([NO_CONFIG, ok(REQUESTS_ONLY), planted], PIP), PY))
    assert cli.main(["--strict", "pip", "install", "requests"]) == cli.BLOCK
    assert "evil-pkg" in capsys.readouterr().err
    assert wrapper == []


def test_r2_r2_3_uv_pip_install_with_planted_metadata_is_blocked(
    monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]]
) -> None:
    replies: list[Reply] = [ok("requests==2.32.3\n"), would_install("evil-pkg==1.0")]
    _use(monkeypatch, UvResolver(FakeRunner(replies, UV), PY))
    assert cli.main(["--strict", "uv", "pip", "install", "requests"]) == cli.BLOCK
    assert wrapper == []


def test_r2_r2_3_ordinary_installs_still_run(
    monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]]
) -> None:
    clean = inspected(("requests", "2.32.3", []))
    pip = FakeRunner([NO_CONFIG, ok(REQUESTS_ONLY), clean], PIP)
    _use(monkeypatch, PipResolver(pip, PY))
    assert cli.main(["pip", "install", "requests==2.32.3"]) == 0
    uv = FakeRunner([ok("requests==2.32.3\n"), would_install()], UV)
    _use(monkeypatch, UvResolver(uv, PY))
    Path("requirements.in").write_text("requests\n", encoding="utf-8")
    assert cli.main(["uv", "pip", "install", "-r", "requirements.in"]) == 0
    assert len(wrapper) == 2
    assert pip.replies == uv.replies == []  # the target environment was asked each time
