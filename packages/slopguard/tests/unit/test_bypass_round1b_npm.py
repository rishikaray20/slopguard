"""Bypass review round 1, re-check (npm): variants still open after the first round of fixes.

Each test reproduces one re-check finding and the fail-closed outcome decided for it (ADR 0008
"Amendment 3, re-check"; facts in docs/verification/resolvers.md and option-tables.md under
"Bypass review round 1, re-check"). The resolver runs on a FakeRunner that runs nothing.
"""

from collections.abc import Sequence
from pathlib import Path

import pytest
from check_world import fake_open_check_service

import slopguard.bootstrap.cli as composition
from slopguard.adapters.commands import index_config
from slopguard.adapters.commands.index_config import index_overrides
from slopguard.adapters.commands.npm_command import NpmCommandParser
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.package import PackageRef
from slopguard.interfaces import cli
from slopguard.ports.parsing import IssueKind

JS, PY = NpmEcosystem(), PyPIEcosystem()


PARSER = NpmCommandParser(JS, PY)


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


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
