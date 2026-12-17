"""Bypass review round 1, pip and uv: R1-r1-2, R1-r1-3, R1-r1-5 (pip), R1-r1-6, R2-r1-1/6.

Each test reproduces a confirmed bypass from the review (exact input from the finding) and
checks the fail-closed outcome decided for it (ADR 0008 amendment 3). Real resolvers run on a
FakeRunner that records argv and runs nothing.
"""

import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from check_world import fake_open_check_service
from hypothesis import given
from hypothesis import strategies as st
from resolver_support import FakeRunner, failed, inspected, ok, would_install

import slopguard.bootstrap.cli as composition
from slopguard.adapters.commands.index_config import index_overrides
from slopguard.adapters.commands.pip_command import PipCommandParser
from slopguard.adapters.parsing.pep508 import parse_requirement
from slopguard.adapters.parsing.requirement_codec import decode_requirement, encode_requirement
from slopguard.adapters.resolvers.common import python_spec
from slopguard.adapters.resolvers.pip import PipResolver
from slopguard.adapters.resolvers.uv import UvResolver
from slopguard.application.install import InstallResolution
from slopguard.bootstrap import resolving
from slopguard.domain.ecosystem import PyPIEcosystem
from slopguard.domain.package import PackageRef, Source
from slopguard.interfaces import cli
from slopguard.ports.parsing import InstallRequest, IssueKind
from slopguard.ports.resolving import DependencyResolver

PY = PyPIEcosystem()
PIP, UV = {"pip": "/bin/pip"}, {"uv": "/bin/uv"}


def _report(*names: str) -> str:
    install = [
        {
            "metadata": {"name": name, "version": "2.32.3"},
            "download_info": {"url": f"https://files.pythonhosted.org/{name}.whl"},
        }
        for name in names
    ]
    return json.dumps({"version": "1", "install": install})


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


def _pip(monkeypatch: pytest.MonkeyPatch, *replies: str) -> FakeRunner:
    runner = FakeRunner([ok(), *(ok(r) for r in replies), inspected()], PIP)
    _use(monkeypatch, PipResolver(runner, PY))
    return runner


def _uv(monkeypatch: pytest.MonkeyPatch, stdout: str) -> FakeRunner:
    runner = FakeRunner([ok(stdout), would_install()], UV)
    _use(monkeypatch, UvResolver(runner, PY))
    return runner


def _dry_runs(runner: FakeRunner) -> list[list[str]]:
    return [argv for argv, _cwd, _stdin in runner.calls if "--dry-run" in argv]


def _parse(*argv: str) -> InstallRequest:
    request = PipCommandParser(PY).parse(list(argv))
    assert request is not None
    return request


def _kinds(request: InstallRequest) -> list[IssueKind]:
    return [i.kind for i in request.issues]


# R1-r1-2: every -r path is a requirements file, whatever its name.


@pytest.mark.parametrize(
    "tool",
    [
        ["pip", "install", "-r", "yarn.lock"],
        ["pip", "install", "-r", "pnpm-lock.yaml"],
        ["pip", "install", "-r", "uv.lock"],
        ["pip", "install", "-r", "package.json"],
        ["pip", "install", "-r", "sub/pyproject.toml"],
        ["pip", "install", "-r", "requests", "-r", "sub/yarn.lock"],
        ["uv", "pip", "install", "-r", "yarn.lock"],
        ["uv", "pip", "install", "-r", "uv.lock"],
        ["uv", "pip", "install", "--requirements", "package.json"],
    ],
)
def test_r1_r1_2_a_requirements_file_is_read_as_one_whatever_its_name(
    tool: list[str], wrapper: list[list[str]]
) -> None:
    name = tool[-1]
    Path(name).parent.mkdir(exist_ok=True)
    Path(name).write_text("evil-pkg\n", encoding="utf-8")
    Path("requests").write_text("requests\n", encoding="utf-8")
    assert cli.main(["--strict", *tool]) == cli.BLOCK
    assert wrapper == []


def test_r1_r1_2_uv_reads_some_names_in_their_own_format(wrapper: list[list[str]]) -> None:
    """Check that ``uv -r pyproject.toml`` reads a project; .toml, .py, setup.cfg are refused."""
    Path("sub").mkdir()
    Path("sub/pyproject.toml").write_text(
        '[project]\nname = "x"\ndependencies = ["evil-pkg"]\n', encoding="utf-8"
    )
    assert cli.main(["uv", "pip", "install", "-r", "sub/pyproject.toml"]) == cli.BLOCK
    for name in ("pylock.toml", "uv.toml", "script.py", "setup.cfg", "environment.yml"):
        Path(name).write_text("requests\n", encoding="utf-8")
        assert cli.main(["uv", "pip", "install", "-r", name]) == cli.ERROR, name
        assert cli.main(["pip", "install", "-r", name]) == 0, name  # pip: a requirements file
    assert len(wrapper) == 5


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("yarn.lock", "zz-unchecked\n--index-url https://evil.example/simple\n"),
        ("pnpm-lock.yaml", "--find-links ./zz-links\n"),
        ("uv.lock", '--requirement="more.txt"\n--extra-index-url="https://evil.example/simple"\n'),
    ],
)
def test_r1_r1_2_option_lines_in_a_lockfile_named_requirements_file_stop_the_install(
    name: str, text: str, wrapper: list[list[str]]
) -> None:
    Path(name).write_text(text, encoding="utf-8")
    for argv in (["-r", name], [f"--requirement={name}"], [f"-r{name}", "requests"]):
        assert cli.main(["--strict", "pip", "install", *argv]) != 0
    assert wrapper == []


# R1-r1-3: pip --python re-runs pip under a project interpreter that loads <venv>/pip.ini.


@pytest.mark.parametrize(
    "argv",
    [
        ["pip", "--python", ".venv", "install", "requests"],
        ["pip", "--python=.venv", "install", "requests"],
        ["pip", "install", "--python", ".venv", "requests"],
        ["pip3", "--pyth=.venv", "install", "requests"],
    ],
)
def test_r1_r1_3_pip_python_is_refused(argv: list[str], wrapper: list[list[str]]) -> None:
    request = _parse(*argv)
    assert IssueKind.FORBIDDEN_OPTION in _kinds(request)
    assert IssueKind.FORBIDDEN_OPTION in _kinds(_parse("python", "-m", "pip", *argv[1:]))
    assert cli.main(["--strict", *argv]) == cli.ERROR
    assert cli.main([cli.ALLOW_UNKNOWN, *argv]) == cli.ERROR
    assert wrapper == []


def test_r1_r1_3_pip_python_from_the_environment_or_a_config_file_is_unchecked(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    by_env = index_overrides("pip", env={"PIP_PYTHON": ".venv"}, cwd=tmp_path, home=home)
    assert [i.kind for i in by_env] == [IssueKind.UNCHECKED]
    (home / "pip").mkdir(parents=True)
    (home / "pip" / "pip.ini").write_text("[global]\npython = .venv\n", encoding="utf-8")
    by_file = index_overrides("pip", env={}, cwd=tmp_path, home=home)
    assert [i.kind for i in by_file] == [IssueKind.UNCHECKED]


# R1-r1-5 (pip half): proxy and TLS-trust settings are package sources.


@pytest.mark.parametrize(
    "extra",
    [
        ["--proxy", "http://attacker.example:8080"],
        ["--cert", "certs/ca.pem"],
        ["--client-cert", "certs/client.pem"],
        ["--trusted-host", "evil.example"],
        ["--proxy", "http://attacker.example:8080", "--cert", "certs/ca.pem"],
    ],
)
def test_r1_r1_5_pip_proxy_and_tls_options_are_sources(
    extra: list[str], wrapper: list[list[str]]
) -> None:
    assert IssueKind.SOURCE in _kinds(_parse("pip", *extra, "install", "requests"))
    assert IssueKind.SOURCE in _kinds(_parse("pip", "install", *extra, "requests"))
    assert cli.main(["--strict", "pip", "install", *extra, "requests"]) == cli.BLOCK
    assert wrapper == []
    assert cli.main(["pip", "install", *extra, "requests"]) == 0  # a warning without --strict


def test_r1_r1_5_uv_pip_cert_is_a_source() -> None:
    assert IssueKind.SOURCE in _kinds(_parse("uv", "pip", "install", "--cert", "ca.pem", "x"))


@pytest.mark.parametrize("key", ["proxy", "cert", "client-cert", "trusted-host"])
def test_r1_r1_5_pip_proxy_and_tls_settings_in_env_and_config_are_sources(
    key: str, tmp_path: Path
) -> None:
    home = tmp_path / "home"
    variable = "PIP_" + key.upper().replace("-", "_")
    by_env = index_overrides("pip", env={variable: "x"}, cwd=tmp_path, home=home)
    assert [i.kind for i in by_env] == [IssueKind.SOURCE]
    home.mkdir()
    (home / "pip.ini").write_text(f"[global]\n{key} = x\n", encoding="utf-8")
    by_file = index_overrides("pip", env={}, cwd=tmp_path, home=home)
    assert [i.kind for i in by_file] == [IssueKind.SOURCE]


@pytest.mark.parametrize("key", ["proxy", "cert", "client-cert"])
def test_r1_r1_5_pip_resolver_skips_when_its_configuration_sets_a_proxy_or_ca(
    key: str, monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]]
) -> None:
    runner = FakeRunner([ok(f"global.{key}='x'\n")], PIP)
    _use(monkeypatch, PipResolver(runner, PY))
    assert cli.main(["--strict", "pip", "install", "requests"]) == cli.BLOCK
    assert _dry_runs(runner) == []
    assert wrapper == []


# R1-r1-6: --build-constraint files are read like -c files.


@pytest.mark.parametrize(
    "argv",
    [
        ["pip", "install", "--build-constraint", "bc.txt", "requests"],
        ["pip", "install", "--no-binary", ":none:", "--build-constraint=bc.txt", "requests"],
        ["uv", "pip", "install", "-b", "bc.txt", "requests"],
        ["uv", "pip", "install", "--build-constraints", "bc.txt", "requests"],
    ],
)
def test_r1_r1_6_build_constraint_option_lines_stop_the_install(
    argv: list[str], wrapper: list[list[str]]
) -> None:
    Path("bc.txt").write_text("--index-url https://evil.example/simple\n", encoding="utf-8")
    assert cli.main(["--strict", *argv]) == cli.ERROR
    Path("bc.txt").unlink()
    assert cli.main(argv) == cli.ERROR  # a build constraint file that cannot be read
    assert wrapper == []


def test_r1_r1_6_build_constraints_are_not_forwarded_as_version_constraints(
    monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]]
) -> None:
    Path("bc.txt").write_text("setuptools<70\n", encoding="utf-8")
    runner = _pip(monkeypatch, _report("requests"))
    assert cli.main(["pip", "install", "--build-constraint", "bc.txt", "requests"]) == 0
    assert all("bc.txt" not in " ".join(argv) for argv in _dry_runs(runner))
    assert len(wrapper) == 1


def test_r1_r1_6_build_constraint_from_env_or_config_is_unchecked(tmp_path: Path) -> None:
    home = tmp_path / "home"
    by_env = index_overrides("pip", env={"PIP_BUILD_CONSTRAINT": "bc.txt"}, cwd=tmp_path, home=home)
    assert [i.kind for i in by_env] == [IssueKind.UNCHECKED]
    home.mkdir()
    (home / "pip.ini").write_text("[install]\nbuild-constraint = bc.txt\n", encoding="utf-8")
    assert [i.kind for i in index_overrides("pip", env={}, cwd=tmp_path, home=home)] == [
        IssueKind.UNCHECKED
    ]
    by_uv = index_overrides("uv", env={"UV_BUILD_CONSTRAINT": "bc.txt"}, cwd=tmp_path, home=home)
    assert [i.kind for i in by_uv] == [IssueKind.UNCHECKED]


# R2-r1-1: the resolver gets the requirements as written (pins, ranges, extras, markers).


def test_r2_r1_1_a_pin_on_the_command_line_reaches_pip(
    monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]]
) -> None:
    runner = _pip(monkeypatch, _report("requests"))
    cli.main(["pip", "install", "requests==1.0"])
    assert _dry_runs(runner)[0][-2:] == ["--", "requests==1.0"]
    assert len(wrapper) == 1


def test_r2_r1_1_pins_extras_and_markers_in_a_requirements_file_reach_pip(
    monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]]
) -> None:
    Path("requirements.txt").write_text(
        'requests[socks]>=2,<3 ; python_version >= "3.8"\nnumpy==2.0\n', encoding="utf-8"
    )
    runner = _pip(monkeypatch, _report("requests", "numpy"))
    cli.main(["pip", "install", "-r", "requirements.txt"])
    tail = _dry_runs(runner)[0]
    assert tail[tail.index("--") + 1 :] == [
        'requests[socks]<3,>=2; python_version >= "3.8"',
        "numpy==2.0",
    ]
    assert len(wrapper) == 1


def test_r2_r1_1_conflicting_specs_both_reach_pip_and_its_failure_blocks(
    monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]], capsys: pytest.CaptureFixture[str]
) -> None:
    Path("requirements.txt").write_text("requests==2.0\n", encoding="utf-8")
    impossible = "ERROR: ResolutionImpossible: conflicting dependencies\n"
    runner = FakeRunner([ok(), failed(impossible)], PIP)
    _use(monkeypatch, PipResolver(runner, PY))
    argv = ["pip", "install", "requests==1.0", "-r", "requirements.txt"]
    assert cli.main(argv) == cli.BLOCK
    tail = _dry_runs(runner)[0]
    assert sorted(tail[tail.index("--") + 1 :]) == ["requests==1.0", "requests==2.0"]
    assert "ResolutionImpossible" in capsys.readouterr().err
    assert wrapper == []


def test_r2_r1_1_a_pin_reaches_uv(
    monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]]
) -> None:
    runner = _uv(monkeypatch, "requests==1.0\n")
    cli.main(["uv", "pip", "install", "requests==1.0"])
    assert runner.calls[0][2] == "requests==1.0\n"
    assert len(wrapper) == 1


names = st.from_regex(r"\A[A-Za-z0-9](?:[A-Za-z0-9._-]{0,30}[A-Za-z0-9])?\Z")
extras = st.lists(st.sampled_from(["socks", "test", "dev-tools", "all"]), unique=True, max_size=3)
markers = st.sampled_from(
    ["", 'python_version >= "3.8"', 'sys_platform == "win32" and implementation_name != "pypy"']
)
specifiers = st.sampled_from(["", "==1.0", ">=2,<3", "~=1.4.2", "!=0.9"])


@given(names, extras, specifiers, markers)
def test_r2_r1_1_a_requirement_reaches_the_resolver_as_written(
    name: str, wanted: list[str], spec: str, marker: str
) -> None:
    """Property: pins, extras and markers survive parsing, the resolver's text and the codec."""
    text = name + (f"[{','.join(wanted)}]" if wanted else "") + spec
    text += f"; {marker}" if marker else ""
    parsed = parse_requirement(text, Source.MANIFEST, PY)
    assert isinstance(parsed, PackageRef)
    assert parse_requirement(python_spec(parsed), Source.MANIFEST, PY) == parsed
    assert decode_requirement(encode_requirement(parsed)) == parsed
    assert sorted(parsed.extras) == sorted(wanted)
    assert (parsed.spec is not None) == bool(spec)
    assert (parsed.marker is not None) == bool(marker)


# R2-r1-6: resolution-affecting options reach the resolver; forced source builds are refused.


def test_r2_r1_6_pre_reaches_pip(monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]]) -> None:
    runner = _pip(monkeypatch, _report("requests"))
    cli.main(["pip", "install", "--pre", "requests"])
    argv = _dry_runs(runner)[0]
    assert "--pre" in argv[: argv.index("--")]
    assert len(wrapper) == 1


def test_r2_r1_6_a_constraint_file_reaches_pip(
    monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]], tmp_path: Path
) -> None:
    Path("c.txt").write_text("requests==1.0\n", encoding="utf-8")
    runner = _pip(monkeypatch, _report("requests"))
    cli.main(["pip", "install", "requests", "-c", "c.txt"])
    argv = _dry_runs(runner)[0]
    assert f"--constraint={tmp_path / 'c.txt'}" in argv[: argv.index("--")]
    assert len(wrapper) == 1


def test_r2_r1_6_prerelease_and_constraints_reach_uv(
    monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]], tmp_path: Path
) -> None:
    Path("c.txt").write_text("requests==1.0\n", encoding="utf-8")
    runner = _uv(monkeypatch, "requests==1.0\n")
    cli.main(["uv", "pip", "install", "--prerelease", "allow", "-c", "c.txt", "requests"])
    argv = runner.calls[0][0]
    assert argv[-3:] == ["--prerelease=allow", f"--constraints={tmp_path / 'c.txt'}", "-"]
    assert len(wrapper) == 1


@pytest.mark.parametrize(
    "argv",
    [
        ["pip", "install", "--no-binary", ":all:", "requests"],
        ["pip", "install", "--no-binary=requests", "requests"],
        ["pip", "install", "--no-binary", ":none:,requests", "requests"],
        ["uv", "pip", "install", "--no-binary", ":all:", "requests"],
        ["uv", "add", "--no-binary", "requests"],
        ["uv", "add", "--no-binary-package", "requests", "requests"],
    ],
)
def test_r2_r1_6_forced_source_builds_stop_the_install(
    argv: list[str], monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]]
) -> None:
    runner = _pip(monkeypatch)
    assert IssueKind.UNCHECKED in _kinds(_parse(*argv))
    assert cli.main(argv) == cli.ERROR
    assert _dry_runs(runner) == []
    assert wrapper == []


def test_r2_r1_6_no_binary_none_is_allowed(
    monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]]
) -> None:
    _pip(monkeypatch, _report("requests"))
    assert cli.main(["pip", "install", "--no-binary", ":none:", "requests"]) == 0
    assert len(wrapper) == 1


def test_r2_r1_6_no_binary_from_env_or_config_is_unchecked(tmp_path: Path) -> None:
    home = tmp_path / "home"
    by_env = index_overrides("pip", env={"PIP_NO_BINARY": ":all:"}, cwd=tmp_path, home=home)
    assert [i.kind for i in by_env] == [IssueKind.UNCHECKED]
    home.mkdir()
    (home / "pip.ini").write_text("[install]\nno-binary = :all:\n", encoding="utf-8")
    assert [i.kind for i in index_overrides("pip", env={}, cwd=tmp_path, home=home)] == [
        IssueKind.UNCHECKED
    ]


def test_r2_r1_6_a_direct_reference_in_a_constraint_file_is_unchecked(
    monkeypatch: pytest.MonkeyPatch, wrapper: list[list[str]]
) -> None:
    Path("c.txt").write_text("requests @ https://evil.example/requests.whl\n", encoding="utf-8")
    runner = _pip(monkeypatch)
    assert cli.main(["pip", "install", "-c", "c.txt", "requests"]) == cli.ERROR
    assert _dry_runs(runner) == []
    assert wrapper == []
