"""R1: the table-driven option parser reads argv the way each tool does, or refuses."""

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from slopguard.adapters.commands.npm_command import NpmCommandParser
from slopguard.adapters.commands.options import (
    AMBIGUOUS,
    OptionKind,
    Role,
    find_verb,
    parse_options,
    specs,
)
from slopguard.adapters.commands.pip_command import PipCommandParser
from slopguard.adapters.commands.tables import npm, pip, uv
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.package import PackageRef
from slopguard.interfaces import cli
from slopguard.ports.parsing import InstallRequest, IssueKind

PY, JS = PyPIEcosystem(), NpmEcosystem()
PIP, NPMP = PipCommandParser(PY), NpmCommandParser(JS, PY)


def parse(argv: list[str]) -> InstallRequest:
    request = PIP.parse(argv) or NPMP.parse(argv)
    assert request is not None, argv
    return request


def kinds(argv: list[str]) -> set[IssueKind]:
    return {i.kind for i in parse(argv).issues}


def names(argv: list[str]) -> list[str]:
    return [r.name.value for r in parse(argv).requirements if isinstance(r, PackageRef)]


def test_pip_expands_unique_prefixes_and_refuses_ambiguous_or_unknown_ones() -> None:
    assert kinds(["pip", "install", "--extra-ind=https://e.example/simple", "x"]) == {
        IssueKind.SOURCE
    }
    assert names(["pip", "install", "--no-depe", "x"]) == ["x"]  # --no-dependencies (hidden alias)
    assert kinds(["pip", "install", "--pypi=https://e.example/simple", "x"]) == {IssueKind.SOURCE}
    assert kinds(["pip", "install", "--source-dir", "src", "x"]) == set()  # alias of --src
    # --no-dep abbreviates both --no-deps and its alias --no-dependencies: pip says ambiguous.
    assert kinds(["pip", "install", "--no-dep", "x"]) == {IssueKind.UNKNOWN_OPTION}
    ambiguous = parse(["pip", "install", "--no-c", "x"]).issues
    assert [i.kind for i in ambiguous] == [IssueKind.UNKNOWN_OPTION]
    assert AMBIGUOUS in ambiguous[0].message
    assert kinds(["pip", "install", "--zz-nope", "x"]) == {IssueKind.UNKNOWN_OPTION}


@pytest.mark.parametrize(
    ("argv", "files"),
    [
        (["pip", "install", "-qqr", "r.txt"], ("r.txt",)),
        (["pip", "install", "-Ur", "r.txt", "x"], ("r.txt",)),
        (["pip", "install", "-rr.txt"], ("r.txt",)),
        # optparse keeps the "=" in -r=FILE (a file named "=FILE"); clap drops it.
        (["pip", "install", "-r=r.txt"], ("=r.txt",)),
        (["uv", "pip", "install", "-r=r.txt"], ("r.txt",)),
        (["uv", "pip", "install", "--requirement", "r.txt"], ("r.txt",)),
    ],
    ids=" ".join,
)
def test_short_options_combine_and_attach_as_each_parser_does(
    argv: list[str], files: tuple[str, ...]
) -> None:
    assert parse(argv).manifest_files == files


def test_values_on_flags_and_missing_values() -> None:
    assert kinds(["uv", "pip", "install", "--trusted-host", "h", "x"]) == {IssueKind.SOURCE}
    assert kinds(["pip", "install", "--pre=yes", "x"]) == {IssueKind.UNKNOWN_OPTION}
    assert kinds(["pip", "install", "-r"]) == {IssueKind.UNCHECKED}  # no value


def test_uv_has_no_abbreviations() -> None:
    assert kinds(["uv", "pip", "install", "--dry-ru", "x"]) == {IssueKind.UNKNOWN_OPTION}
    assert names(["uv", "pip", "install", "--dry-run", "x"]) == ["x"]


def test_unread_inputs_are_unchecked() -> None:
    assert kinds(["pip", "install", "--requirements-from-script", "s.py"]) == {IssueKind.UNCHECKED}


def test_npm_reads_options_like_nopt() -> None:
    assert names(["npm", "install", "--save", "false", "x"]) == ["x"]  # --bool false
    assert names(["npm", "install", "--color", "always", "x"]) == ["x"]
    assert names(["npm", "install", "--color", "x"]) == ["x"]  # "x" is not a color value
    assert names(["npm", "install", "-gS", "x"]) == ["x"]
    assert kinds(["npm", "install", "-registry=https://e.example/", "x"]) == {IssueKind.SOURCE}
    scoped = kinds(["npm", "install", "--@e:registry=https://e.example/", "x"])
    assert scoped == {IssueKind.SOURCE, IssueKind.UNKNOWN_OPTION}  # allow-unknown keeps SOURCE
    assert kinds(["npm", "install", "--zz-nope", "x"]) == {IssueKind.UNKNOWN_OPTION}


@pytest.mark.parametrize(
    "argv",
    [
        ["npm", "install", "--dry", "x"],
        ["npm", "install", "--wor", "pkg-a", "x"],  # nopt: --workspace pkg-a
        ["npm", "install", "-regis=https://e.example/", "x"],
        ["npx", "--pack", "a", "b"],
        ["pnpm", "add", "--filt", "a", "x"],
        ["yarn", "add", "--exa", "x"],
    ],
    ids=" ".join,
)
def test_npm_style_abbreviations_are_refused_even_when_unknown_options_are_allowed(
    argv: list[str],
) -> None:
    assert IssueKind.FORBIDDEN_OPTION in kinds(argv)


def test_every_npm_config_key_is_read_on_every_command() -> None:
    assert names(["npm", "install", "--fetch-retries", "3", "x"]) == ["x"]
    assert names(["npm", "ci", "--maxsockets", "4"]) == []
    for argv in (
        ["npm", "install", "--no-strict-ssl", "x"],
        ["npm", "install", "--strict-ssl", "false", "x"],
        ["npm", "install", "--https-proxy", "http://proxy.example:8080", "x"],
        ["npm", "exec", "--cafile", "ca.pem", "x"],
    ):
        assert kinds(argv) == {IssueKind.SOURCE}, argv
    assert IssueKind.FORBIDDEN_OPTION in kinds(["npm", "install", "--node-options", "-r ./a", "x"])


def test_npm_string_options_leave_a_following_option_alone() -> None:
    # nopt: --tag is a String, so "-w" is not its value and pkg-a is the workspace.
    assert kinds(["npm", "install", "--tag", "-w", "pkg-a", "x"]) == {IssueKind.UNCHECKED}
    assert names(["npm", "install", "--tag", "-w", "pkg-a", "x"]) == ["x"]
    # --cache is a path, which nopt fills with whatever comes next.
    assert names(["npm", "install", "--cache", "-w", "x"]) == ["x"]
    assert names(["npm", "install", "--registry", "--", "x"]) == ["x"]


def test_options_before_the_npm_verb_use_the_verb_table() -> None:
    assert names(["npm", "--save-dev", "install", "x"]) == ["x"]
    assert names(["npm", "-p", "install", "x"]) == ["x"]  # -p is --parseable in npm itself


@pytest.mark.parametrize(
    "argv",
    [
        ["npx", "--zz-unknown", "bar", "baz"],  # npx-cli would run baz, not bar
        ["npx", "-c", "npm install evil"],
        ["npm", "exec", "--call", "npm install evil"],
        ["npm", "exec", "-c", "x"],
        ["pnpm", "dlx", "-c", "x"],
        ["pnpx", "--shell-mode", "x"],
    ],
    ids=" ".join,
)
def test_runner_shell_commands_and_ambiguous_packages_are_forbidden(argv: list[str]) -> None:
    assert IssueKind.FORBIDDEN_OPTION in kinds(argv)


def test_runners_check_the_package_they_run() -> None:
    assert names(["npx", "-p", "a", "b"]) == ["a"]
    assert names(["npx", "tool", "--flag", "x"]) == ["tool"]  # after the package: its args
    assert names(["npm", "exec", "--", "tool", "--flag"]) == ["tool"]
    assert kinds(["npm", "exec", "tool", "--fix"]) == {IssueKind.UNKNOWN_OPTION}


def test_targets_and_workspaces_are_unchecked_but_install_locations_are_not() -> None:
    assert kinds(["uv", "--directory", "d", "pip", "install", "x"]) == {IssueKind.UNCHECKED}
    assert kinds(["npm", "install", "-w", "pkg-a", "x"]) == {IssueKind.UNCHECKED}
    assert parse(["pip", "install", "--target", "vendor", "x"]).issues == ()
    assert parse(["npm", "install", "-g", "--prefix", "/opt/n", "x"]).issues == ()


def test_the_engine_finds_the_verb_after_leading_options() -> None:
    index, head = find_verb(["-v", "--cache-dir", "c", "install", "x"], pip.PIP_GENERAL)
    assert index == 3
    assert [o.typed for o in head.occurrences] == ["-v", "--cache-dir"]
    assert find_verb(["--", "install"], pip.PIP_GENERAL)[0] is None


def test_compact_table_format() -> None:
    (spec,) = specs("-x --example : value requirements optional=a,b  # comment")
    assert spec.names == ("-x", "--example")
    assert spec.kind is OptionKind.VALUE
    assert spec.role is Role.REQUIREMENTS
    assert spec.optional_values == {"a", "b"}
    parsed = parse_options(["--index", "u", "x"], uv.UV_ADD)
    assert [o.value for o in parsed.occurrences if o.spec.kind is OptionKind.SOURCE] == ["u"]
    assert npm.NPM_INSTALL.get("--no-such") is None


def _recorder(monkeypatch: pytest.MonkeyPatch) -> list[Sequence[str]]:
    ran: list[Sequence[str]] = []

    def fake(argv: Sequence[str]) -> int:
        ran.append(argv)
        return 0

    monkeypatch.setattr(cli, "run_real_installer", fake)
    return ran


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SLOPGUARD_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


def test_unknown_options_stop_the_install_unless_allowed_and_logged(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran = _recorder(monkeypatch)
    argv = ["pip", "install", "--zz-new-option", "x"]
    assert cli.main(["--offline", *argv]) == cli.ERROR
    assert cli.ALLOW_UNKNOWN in capsys.readouterr().err
    assert ran == []
    assert cli.main(["--offline", cli.ALLOW_UNKNOWN, *argv]) == 0
    assert cli.main(["--offline", "pip", "install", cli.ALLOW_UNKNOWN, "--zz-new-option", "x"]) == 0
    assert ran == [argv, argv]  # the slopguard flag is never passed on
    assert "accepted option not in slopguard's table" in capsys.readouterr().err
    lines = (home / "allowed-unknown-options.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["tool"] for line in lines] == ["pip", "pip"]


def test_forbidden_options_stop_the_install_even_when_unknown_ones_are_allowed(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    del home
    ran = _recorder(monkeypatch)
    for argv in (["npx", "-c", "npm i evil"], ["npx", "--zz", "bar", "baz"]):
        assert cli.main(["--offline", cli.ALLOW_UNKNOWN, *argv]) == cli.ERROR
    assert ran == []
    assert "was not run" in capsys.readouterr().err


def test_the_allow_flag_after_double_dash_belongs_to_the_tool(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    del home
    ran = _recorder(monkeypatch)
    argv = ["npm", "install", "--", cli.ALLOW_UNKNOWN]
    assert cli.main(["--offline", *argv]) == 0  # checked as a package name (unverified offline)
    assert ran == [argv]  # and handed to npm unchanged
