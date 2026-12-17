"""Bypass review round 1, re-check (pip and uv group): variants the first fixes left open.

1. ``uv -r x.pyw`` is a PEP 723 script for uv; 2. uv configuration the resolver never sees
(``uv pip compile --no-config``); 3. ``UV_NO_BINARY`` / ``UV_NO_BINARY_PACKAGE``; 4. direct
references stay unresolved when resolver mode is skipped (ADR 0008 amendment 3, re-check).
"""

from collections.abc import Sequence
from pathlib import Path

import pytest
from check_world import fake_open_check_service

import slopguard.bootstrap.cli as composition
from slopguard.adapters.commands.index_config import index_overrides
from slopguard.adapters.commands.pip_command import PipCommandParser
from slopguard.application.install import InstallResolution
from slopguard.bootstrap import resolving
from slopguard.domain.ecosystem import PyPIEcosystem
from slopguard.domain.package import Requirement
from slopguard.interfaces import cli
from slopguard.ports.parsing import InstallRequest, IssueKind
from slopguard.ports.resolving import Resolution, ResolutionStatus

PY = PyPIEcosystem()
SCRIPT = '# /// script\n# dependencies = ["evil-pkg"]\n# ///\n'
DIRECT = "mypkg @ https://example.invalid/mypkg-1.0.tar.gz"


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


class _Skipping:
    """A resolver that is never able to run (no network), for every tool."""

    def __init__(self) -> None:
        self.asked: list[Sequence[Requirement]] = []

    @property
    def tools(self) -> frozenset[str]:
        return frozenset({"pip", "uv", "npm"})

    def resolve(self, request: InstallRequest, requirements: Sequence[Requirement]) -> Resolution:
        self.asked.append(requirements)
        notice = f"{request.tool} could not reach the registry (dns error)"
        return Resolution(ResolutionStatus.SKIPPED, request.tool, notice=notice)


@pytest.fixture
def skipping(monkeypatch: pytest.MonkeyPatch) -> _Skipping:
    resolver = _Skipping()
    monkeypatch.setattr(resolving, "install_resolution", lambda _p: InstallResolution([resolver]))
    return resolver


def _uv_issues(tmp_path: Path, name: str, text: str) -> list[IssueKind]:
    (tmp_path / name).write_text(text, encoding="utf-8")
    found = index_overrides("uv", env={}, cwd=tmp_path, home=tmp_path / "home")
    return [i.kind for i in found]


# Item 1: uv reads "-r x.pyw" (any case) as a PEP 723 script, like "-r x.py".


@pytest.mark.parametrize("name", ["s.pyw", "S.PYW", "s.Py"])
@pytest.mark.parametrize("verb", [["pip", "install"], ["add"]])
def test_uv_reads_a_pyw_requirement_file_as_a_script_so_it_is_unchecked(
    name: str, verb: list[str], wrapper: list[list[str]]
) -> None:
    Path(name).write_text(SCRIPT + "requests\n", encoding="utf-8")
    argv = ["uv", *verb, "-r", name, *(["requests"] if verb == ["add"] else [])]
    request = PipCommandParser(PY).parse(argv)
    assert request is not None
    assert name not in request.requirement_files
    assert cli.main(argv) == cli.ERROR
    assert wrapper == []


def test_pip_still_reads_a_pyw_file_as_requirements(wrapper: list[list[str]]) -> None:
    Path("s.pyw").write_text(SCRIPT + "requests\n", encoding="utf-8")
    assert cli.main(["pip", "install", "-r", "s.pyw"]) == 0
    assert len(wrapper) == 1


@pytest.mark.parametrize("name", ["s.pyi", "s.pyz", "s.ipynb", "foo.cfg", "environment.yaml"])
def test_uv_reads_other_suffixes_as_requirements_files(name: str, wrapper: list[list[str]]) -> None:
    """Probe P-R1b-2: these names are requirements files for uv, so their names are checked."""
    Path(name).write_text("evil-pkg\n", encoding="utf-8")
    assert cli.main(["uv", "pip", "install", "-r", name]) == cli.BLOCK
    assert wrapper == []


# Item 2: uv settings that change what is resolved, built or fetched, unseen by the resolver.


@pytest.mark.parametrize(
    "text",
    [
        "no-binary = true\n",
        'no-binary-package = ["requests"]\n',
        '[pip]\nno-binary = [":all:"]\n',
        '[pip]\nno-binary = ["requests"]\n',
        'constraint-dependencies = ["zz-slopguard-probe-pin==1.0"]\n',
        'override-dependencies = ["zz-slopguard-probe-pin==1.0"]\n',
        'build-constraint-dependencies = ["setuptools<70"]\n',
        'exclude-dependencies = ["idna"]\n',
        '[[dependency-metadata]]\nname = "x"\nversion = "1"\nrequires-dist = ["evil-pkg"]\n',
        '[extra-build-dependencies]\nx = ["evil-pkg"]\n',
        'prerelease = "allow"\n',
        '[pip]\nprerelease = "allow"\n',
        'prerelease-package = ["x:allow"]\n',
        'resolution = "lowest"\n',
        '[pip]\nresolution = "lowest-direct"\n',
        'exclude-newer = "2020-01-01T00:00:00Z"\n',
        '[pip]\nexclude-newer = "2020-01-01T00:00:00Z"\n',
        'exclude-newer-package = { x = "2020-01-01T00:00:00Z" }\n',
        'fork-strategy = "fewest"\n',
        'index-strategy = "unsafe-best-match"\n',
        '[pip]\npython-version = "3.8"\n',
        '[pip]\npython-platform = "linux"\n',
        '[pip]\ngroup = ["../other/pyproject.toml:dev"]\n',
        "no_binary = true\n",  # read as uv would never; fail closed on the spelling too
    ],
)
def test_uv_toml_settings_the_resolver_does_not_see_are_unchecked(
    text: str, tmp_path: Path
) -> None:
    assert _uv_issues(tmp_path, "uv.toml", text) == [IssueKind.UNCHECKED]


@pytest.mark.parametrize(
    "table",
    [
        '[tool.uv]\nconstraint-dependencies = ["zz-slopguard-probe-pin==1.0"]\n',
        "[tool.uv]\nno-binary = true\n",
        '[tool.uv.pip]\nprerelease = "allow"\n',
        '[tool.uv.sources]\nrequests = { git = "https://evil.example/requests" }\n',
        '[tool.uv.sources]\nrequests = { url = "https://evil.example/r.whl" }\n',
        '[tool.uv.sources]\nrequests = { path = "../requests" }\n',
        '[tool.uv.sources]\nrequests = [{ index = "pypi" }, { git = "https://evil.example/r" }]\n',
        "[tool.uv]\nsources = 1\n",  # unreadable: fail closed
    ],
)
def test_pyproject_tool_uv_settings_the_resolver_does_not_see_are_unchecked(
    table: str, tmp_path: Path
) -> None:
    text = '[project]\nname = "p"\nversion = "0"\n' + table
    assert _uv_issues(tmp_path, "pyproject.toml", text) == [IssueKind.UNCHECKED]


@pytest.mark.parametrize(
    "text",
    [
        'http-proxy = "http://attacker.example:8080"\n',
        'https-proxy = "http://attacker.example:8080"\n',
        '[[proxy-index]]\nurl = "https://evil.example/simple"\n',
        'allow-insecure-host = ["evil.example"]\n',
        'torch-backend = "cpu"\n',
        '[pip]\ntorch-backend = "cpu"\n',
    ],
)
def test_uv_proxy_and_trust_settings_are_sources(text: str, tmp_path: Path) -> None:
    assert _uv_issues(tmp_path, "uv.toml", text) == [IssueKind.SOURCE]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "no-binary = false\n",
        '[pip]\nno-binary = [":none:"]\n',
        "[pip]\nno-binary = []\n",
        'prerelease = "if-necessary"\n',
        'resolution = "highest"\n',
        'fork-strategy = "requires-python"\n',
        'index-strategy = "first-index"\n',
        "exclude-newer = false\n",
        "constraint-dependencies = []\n",
        'cache-dir = ".uv-cache"\nlink-mode = "copy"\ncompile-bytecode = true\n',
        'no-build-isolation-package = ["x"]\nno-build = true\nonly-binary = ["x"]\n',
        '[pip]\nextra = ["socks"]\nall-extras = true\nno-deps = true\npython = "3.12"\n',
        'required-version = ">=0.5"\nnative-tls = true\n',
    ],
)
def test_uv_settings_that_change_nothing_fetched_are_allowed(text: str, tmp_path: Path) -> None:
    assert _uv_issues(tmp_path, "uv.toml", text) == []


def test_an_ordinary_uv_project_is_allowed(tmp_path: Path) -> None:
    text = (
        '[project]\nname = "p"\nversion = "0"\ndependencies = ["requests"]\n'
        '[tool.uv]\ndev-dependencies = ["pytest"]\npackage = false\n'
        '[tool.uv.sources]\ntorch = { index = "pypi" }\nmember = { workspace = true }\n'
    )
    assert _uv_issues(tmp_path, "pyproject.toml", text) == []


@pytest.mark.parametrize(
    "text",
    [
        "no-binary = true\n",
        'constraint-dependencies = ["requests==1.0"]\n',
        'prerelease = "allow"\n',
    ],
)
def test_uv_config_unseen_by_the_resolver_stops_the_install(
    text: str, wrapper: list[list[str]]
) -> None:
    Path("uv.toml").write_text(text, encoding="utf-8")
    assert cli.main(["uv", "pip", "install", "requests"]) == cli.ERROR
    assert cli.main([cli.PARSE_ONLY, "uv", "add", "requests"]) == cli.ERROR
    assert wrapper == []


def test_uv_install_in_a_plain_project_still_runs(wrapper: list[list[str]]) -> None:
    Path("uv.toml").write_text('cache-dir = ".cache"\n', encoding="utf-8")
    Path("requirements.in").write_text("requests==2.32.3\n", encoding="utf-8")
    assert cli.main(["uv", "pip", "install", "-r", "requirements.in"]) == 0
    assert len(wrapper) == 1


# Item 3: uv add honours UV_NO_BINARY and UV_NO_BINARY_PACKAGE (forced source builds).


@pytest.mark.parametrize(
    ("variable", "value"), [("UV_NO_BINARY", "1"), ("UV_NO_BINARY_PACKAGE", "requests")]
)
def test_uv_no_binary_environment_is_unchecked(variable: str, value: str, tmp_path: Path) -> None:
    found = index_overrides("uv", env={variable: value}, cwd=tmp_path, home=tmp_path / "home")
    assert [i.kind for i in found] == [IssueKind.UNCHECKED]
    assert variable in found[0].location


def test_uv_resolution_environment_is_seen_by_the_resolver(tmp_path: Path) -> None:
    """Uv pip compile reads UV_PRERELEASE and the like itself (it inherits the environment)."""
    env = {"UV_PRERELEASE": "allow", "UV_RESOLUTION": "lowest", "UV_EXCLUDE_NEWER": "2020-01-01"}
    assert index_overrides("uv", env=env, cwd=tmp_path, home=tmp_path / "home") == ()


# Item 4: in resolver mode a direct reference is unresolved even when resolution is skipped.


@pytest.mark.parametrize(
    "argv",
    [
        ["pip", "install", "--index-url", "https://pypi.example.invalid/simple", DIRECT],
        ["pip", "install", "--trusted-host", "evil.example", DIRECT],
        ["uv", "pip", "install", "--index-url", "https://pypi.example.invalid/simple", DIRECT],
        ["npm", "install", "--no-strict-ssl", "express@evil.example:u/r"],
        ["npm", "install", "--registry", "https://registry.example.invalid/", "x@./vendor"],
    ],
)
def test_a_direct_reference_blocks_when_a_source_skips_resolution(
    argv: list[str], skipping: _Skipping, wrapper: list[list[str]]
) -> None:
    assert cli.main(argv) == cli.BLOCK
    assert skipping.asked == []
    assert wrapper == []


@pytest.mark.parametrize(
    "argv",
    [
        ["pip", "install", DIRECT],
        ["pip", "install", "-e", "."],
        ["uv", "pip", "install", "git+https://evil.example/r.git"],
        ["npm", "install", "express@evil.example:u/r"],
    ],
)
def test_a_direct_reference_blocks_offline_or_without_network(
    argv: list[str], skipping: _Skipping, wrapper: list[list[str]]
) -> None:
    assert cli.main(["--offline", *argv]) == cli.BLOCK
    assert skipping.asked == []
    assert cli.main(argv) == cli.BLOCK
    assert len(skipping.asked) == 1
    assert wrapper == []


def test_a_direct_reference_blocks_when_no_resolver_serves_the_tool(
    wrapper: list[list[str]], capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["pip", "install", DIRECT]) == cli.BLOCK
    captured = capsys.readouterr()
    assert "resolution was skipped" in captured.out + captured.err
    assert wrapper == []


def test_parse_only_keeps_a_direct_reference_as_a_warning(
    skipping: _Skipping, wrapper: list[list[str]]
) -> None:
    assert cli.main([cli.PARSE_ONLY, "pip", "install", DIRECT]) == 0
    assert cli.main([cli.PARSE_ONLY, "--strict", "pip", "install", DIRECT]) == 2  # WARN
    assert skipping.asked == []
    assert len(wrapper) == 1


@pytest.mark.parametrize(
    "argv",
    [
        ["pip", "install", "requests==2.32.3"],
        ["npm", "install", "express@^4.21.0"],
        ["pip", "install", "--index-url", "https://pypi.example.invalid/simple", "requests"],
    ],
)
def test_named_packages_still_install_when_resolution_is_skipped(
    argv: list[str], skipping: _Skipping, wrapper: list[list[str]]
) -> None:
    assert cli.main(["--offline", *argv]) == 0
    assert cli.main(argv) == 0
    assert len(wrapper) == 2
