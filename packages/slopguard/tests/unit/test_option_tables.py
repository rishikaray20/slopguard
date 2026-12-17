"""R1: every option table matches the tool's own --help (fixture, and live when installed).

A new or unclassified option in a tool upgrade fails here: update the fixture under
docs/verification/fixtures/option-tables/ and classify the option in the table.
"""

import json
import re
import shutil
import subprocess
from collections.abc import Iterable
from pathlib import Path

import pytest

from slopguard.adapters.commands.options import OptionKind, OptionTable, Role
from slopguard.adapters.commands.tables import npm, pip, pnpm, uv, yarn

FIXTURES = Path(__file__).parents[4] / "docs" / "verification" / "fixtures" / "option-tables"
# Lines of pip (2 spaces) and clap (2 or 6 spaces) help that start an option.
_HELP_LINE = re.compile(
    r"^(?: {2}| {6})(?:(?P<short>-[A-Za-z]), )?(?P<long>--[a-z0-9][a-z0-9-]*)(?P<value> <)?",
    re.MULTILINE,
)
_NAME = re.compile(r"(?<![\w-])--?[A-Za-z][\w-]*")
_VALUE_ROLES = {Role.REQUIREMENTS, Role.CONSTRAINTS, Role.EDITABLE, Role.PACKAGE, Role.GROUP}

type Options = dict[str, bool]  # name -> takes a value


def help_options(text: str) -> Options:
    """Options of pip (optparse) or uv (clap) --help output."""
    found: Options = {}
    for match in _HELP_LINE.finditer(text):
        value = match["value"] is not None
        found[match["long"]] = value
        if match["short"]:
            found[match["short"]] = value
    return found


def npm_help_options(text: str) -> Options:
    """Options of ``npm <verb> --help``: bracket groups such as ``[-w|--workspace <name>]``."""
    section = text.split("Options:", 1)[1].split("\n\n", 1)[0]
    found: Options = {}
    for group in re.findall(r"\[([^\[\]]+)", section):
        head, _, _ = group.partition("<")
        for name in _NAME.findall(head):
            found[name] = "<" in group
    return found


def doc_names(text: str, heading: str) -> set[str]:
    """Option names in the headings of a docs page (yarn, pnpm), ``--[no-]x`` expanded."""
    names: set[str] = set()
    for line in text.splitlines():
        if not line.startswith(heading):
            continue
        expanded = line.replace("--[no-]", "--no-").replace("[no-]", "")
        names |= set(_NAME.findall(line.replace("--[no-]", "--"))) | set(_NAME.findall(expanded))
    return {n for n in names if not n.startswith("-#")}


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def table_options(table: OptionTable) -> Options:
    return {n: s.takes_value for s in table.specs for n in s.names}


def _union(names: str | tuple[str, ...]) -> Options:
    found: Options = {}
    for name in (names,) if isinstance(names, str) else names:
        found |= help_options(fixture(name))
    return found


PIP_PARSERS = ("pip-25.3_install_parser_options.json", "pip-26.3.1_install_parser_options.json")


def pip_parser(*parsers: str) -> Options:
    """Every option string pip 25.3's and 26.3.1's parsers register, hidden aliases included."""
    dumps = [json.loads(fixture(name)) for name in PIP_PARSERS]
    return {
        name: option["takes_value"]
        for dump in dumps
        for parser in parsers
        for option in dump[parser]
        for name in option["short"] + option["long"]
    }


def uv_source(*groups: str) -> Options:
    """Options (and hidden aliases) of uv-cli's argument structs at the fixture's tag.

    The scan infers "takes a value" from the Rust type, which is wrong for counters such as
    ``-v``; callers let ``--help`` override it.
    """
    scan = json.loads(fixture("uv-0.13.16_cli-source-options.json"))["commands"]
    found: Options = {}
    for option in (o for group in groups for o in scan[group] if o["long"]):
        longs = [option["long"], *option["aliases"]]
        shorts = [option["short"]] if option["short"] else []
        found |= dict.fromkeys(
            [f"--{n}" for n in longs] + [f"-{s}" for s in shorts], option["takes_value"]
        )
    return found


PIP_HELP = ("pip-25.3_pip-install--help.txt", "pip-26.3.1_pip-install--help.txt")
EXACT = [
    (_union(PIP_HELP) | pip_parser("install", "main_parser"), pip.PIP_INSTALL),
    (uv_source("GlobalArgs") | _union("uv-0.13.16_uv--help.txt"), uv.UV_GLOBAL),
    (
        uv_source("PipInstallArgs", "GlobalArgs") | _union("uv-0.13.16_uv-pip-install--help.txt"),
        uv.UV_PIP_INSTALL,
    ),
    (uv_source("AddArgs", "GlobalArgs") | _union("uv-0.13.16_uv-add--help.txt"), uv.UV_ADD),
]


@pytest.mark.parametrize(
    ("expected", "table"), EXACT, ids=["pip install", "uv", "uv pip install", "uv add"]
)
def test_pip_and_uv_tables_equal_their_help_and_parsers(
    expected: Options, table: OptionTable
) -> None:
    """--help, plus the parser's own hidden options and aliases, and nothing else."""
    assert table_options(table) == expected


def test_option_subsets_come_from_the_same_sources() -> None:
    general = _union(("pip-25.3_pip--help.txt", "pip-26.3.1_pip--help.txt"))
    assert table_options(pip.PIP_GENERAL).items() <= (general | pip_parser("main_parser")).items()
    uv_pip = uv_source("GlobalArgs") | help_options(fixture("uv-0.13.16_uv-pip--help.txt"))
    assert table_options(uv.UV_PIP).items() <= uv_pip.items()


def npm_config() -> set[str]:
    """Every name nopt accepts in npm 11.9.0: config keys, their ``--no-`` forms, shorthands."""
    config = json.loads(fixture("npm-11.9.0_config-definitions.json"))
    keys = set(config["definitions"])
    shorthands = {f"-{s}" if len(s) == 1 else f"--{s}" for s in config["shorthands"]}
    return {f"--{k}" for k in keys} | {f"--no-{k}" for k in keys} | shorthands


NPM_HELP = [
    ("npm-11.9.0_npm-install--help.txt", npm.NPM_INSTALL),
    ("npm-11.9.0_npm-ci--help.txt", npm.NPM_CI),
    ("npm-11.9.0_npm-exec--help.txt", npm.NPM_EXEC),
]


@pytest.mark.parametrize(("name", "table"), NPM_HELP, ids=[e[0] for e in NPM_HELP])
def test_npm_tables_are_every_config_name_and_agree_with_help(
    name: str, table: OptionTable
) -> None:
    """Nopt accepts every config key on every command (OT31), so every table lists them all."""
    assert table.names == npm_config()
    listed = npm_help_options(fixture(name))
    assert listed.items() <= table_options(table).items()


def test_npm_config_md_documents_the_same_names() -> None:
    config = fixture("npm-11.9.0_docs_config.md")
    documented = {f"--{c}" for c in re.findall(r"^#### `([\w-]+)`", config, re.MULTILINE)}
    assert documented <= npm_config()
    assert npm.NPM_ANY.names == npm_config()


def test_npx_pre_scan_data_is_npx_cli_and_the_config_definitions() -> None:
    """The npx pre-scan (npx.py) uses npm's shorthands, Boolean keys and npx-cli's lists."""
    source = fixture("npm-11.9.0_bin_npx-cli.js.txt")
    config = json.loads(fixture("npm-11.9.0_config-definitions.json"))
    assert {k: tuple(v) for k, v in config["shorthands"].items()} == npm.SHORTHANDS
    boolean = {k for k, d in config["definitions"].items() if "Boolean" in _types(d["type"])}
    assert npm.NPX_SWITCHES & set(config["definitions"]) == boolean
    listed = re.findall(r"'([\w-]+)',", source)
    assert set(listed) >= npm.NPX_REMOVED | npm.NPX_VALUE_KEYS
    assert {"no-install", "quiet", "q", "version", "v", "help", "h"} <= npm.NPX_SWITCHES
    assert all(f"case '{k}':" in source for k in npm.NPX_REWRITES)
    assert all(f"'{v.partition('=')[0]}" in source for v in npm.NPX_REWRITES.values())


_TYPE_NAMES = {"Boolean", "String", "Number", "Array", "path", "url", "semver", "Date", "Umask"}
# --no-local-address takes this host's own IP addresses (redacted in the fixture): refused.
_NOT_MODELLED = {"--no-local-address"}


def _types(declared: object) -> list[object]:
    return declared if isinstance(declared, list) else [declared]


def _words(types: list[object]) -> frozenset[str]:
    """Return the literal words of a nopt type list (``null`` for None; ``""`` not modelled)."""
    literal = (t for t in types if not isinstance(t, bool) and t not in _TYPE_NAMES)
    return frozenset("null" if t is None else str(t) for t in literal if t != "")


def _nopt_flag(types: list[object]) -> tuple[bool, frozenset[str], bool, bool]:
    """How nopt's Boolean branch reads the next word for a key of these types (nopt-lib.js)."""
    listed = len(types) > 1
    if not listed:
        return False, frozenset(), False, False
    return False, _words(types), "String" in types, "Number" in types


def _consumes(name: str, table: OptionTable) -> tuple[bool, frozenset[str], bool, bool] | None:
    spec = table.get(name)
    if spec is None or name in _NOT_MODELLED:
        return None
    return spec.takes_value, spec.optional_values, spec.optional_string, spec.optional_number


def test_npm_options_take_a_following_word_as_nopt_does() -> None:
    """``--key`` and ``--no-key`` take the words nopt gives them, by the key's own type."""
    config = json.loads(fixture("npm-11.9.0_config-definitions.json"))
    for key, definition in config["definitions"].items():
        types = _types(definition["type"])
        negative = _consumes(f"--no-{key}", npm.NPM_INSTALL)
        assert negative in {None, _nopt_flag(types)}, key
        spec = npm.NPM_INSTALL.get(f"--{key}")
        assert spec is not None, key
        if "Boolean" in types:
            assert _consumes(f"--{key}", npm.NPM_INSTALL) == _nopt_flag(types), key
        else:
            assert spec.takes_value, key
            assert spec.no_dash_value == (types == ["String"]), key


DOCS = [
    (
        ("yarn-classic-docs_cli-add.txt", "#####"),
        ("yarn-berry-docs_cli-add.txt", "####"),
        yarn.YARN_ADD,
    ),
    (
        ("yarn-classic-docs_cli-install.txt", "#####"),
        ("yarn-berry-docs_cli-install.txt", "####"),
        yarn.YARN_INSTALL,
    ),
    (("yarn-berry-docs_cli-dlx.txt", "####"), None, yarn.YARN_DLX),
    (("pnpm-docs_cli-add.txt", "###"), None, pnpm.PNPM_ADD),
    (("pnpm-docs_cli-install.txt", "###"), None, pnpm.PNPM_INSTALL),
    (("pnpm-docs_cli-dlx-pnx.txt", "###"), None, pnpm.PNPM_DLX),
]


def _documented(pages: Iterable[tuple[str, str] | None]) -> set[str]:
    return {n for page in pages if page for n in doc_names(fixture(page[0]), page[1])}


@pytest.mark.parametrize(
    ("first", "second", "table"), DOCS, ids=[d[2].tool + " " + d[2].verb for d in DOCS]
)
def test_yarn_and_pnpm_tables_match_their_docs(
    first: tuple[str, str], second: tuple[str, str] | None, table: OptionTable
) -> None:
    documented = _documented([first, second])
    assert documented <= table.names, sorted(documented - table.names)
    every_page = _documented([*(d[0] for d in DOCS), *(d[1] for d in DOCS)])
    yarn_install_page = doc_names(fixture("yarn-classic-docs_cli-install.txt"), "#####")
    assert table.names <= every_page | yarn_install_page, sorted(table.names - every_page)


ALL_TABLES = [
    pip.PIP_GENERAL, pip.PIP_INSTALL, uv.UV_GLOBAL, uv.UV_PIP, uv.UV_PIP_INSTALL, uv.UV_ADD,
    npm.NPM_INSTALL, npm.NPM_CI, npm.NPM_EXEC, npm.NPM_ANY, yarn.YARN_ADD,
    yarn.YARN_INSTALL, yarn.YARN_DLX, pnpm.PNPM_ADD, pnpm.PNPM_INSTALL, pnpm.PNPM_DLX,
]  # fmt: skip


@pytest.mark.parametrize("table", ALL_TABLES, ids=[f"{t.tool} {t.verb}" for t in ALL_TABLES])
def test_every_option_is_classified_consistently(table: OptionTable) -> None:
    for spec in table.specs:
        if spec.role in _VALUE_ROLES:
            assert spec.takes_value, spec
        if spec.role in {Role.PROJECT, Role.WORKSPACE, Role.GLOBAL}:
            assert spec.kind is OptionKind.TARGET, spec
        assert all(n.startswith("-") for n in spec.names), spec


LIVE = [
    ("pip", ["install", "--help"], pip.PIP_INSTALL, help_options),
    ("uv", ["pip", "install", "--help"], uv.UV_PIP_INSTALL, help_options),
    ("uv", ["add", "--help"], uv.UV_ADD, help_options),
    ("uv", ["--help"], uv.UV_GLOBAL, help_options),
    ("npm", ["install", "--help"], npm.NPM_INSTALL, npm_help_options),
    ("npm", ["ci", "--help"], npm.NPM_CI, npm_help_options),
    ("npm", ["exec", "--help"], npm.NPM_EXEC, npm_help_options),
]


@pytest.mark.parametrize(
    ("tool", "args", "table", "extract"), LIVE, ids=[" ".join([e[0], *e[1]]) for e in LIVE]
)
def test_the_installed_tool_has_no_unclassified_option(
    tool: str, args: list[str], table: OptionTable, extract: object
) -> None:
    program = shutil.which(tool)
    if program is None:
        pytest.skip(f"{tool} is not installed here; the fixture test still runs")
    completed = subprocess.run(  # noqa: S603 - the installed tool's own --help, fixed argv
        [program, *args], capture_output=True, text=True, timeout=60, check=False
    )
    assert callable(extract)
    live: Options = extract(completed.stdout)
    unclassified = set(live) - table.names
    assert not unclassified, f"{tool} {' '.join(args)}: classify {sorted(unclassified)}"
    assert live.items() <= table_options(table).items()
