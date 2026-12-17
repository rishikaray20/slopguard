"""R1 conformance check (2026-12-17): where the option tables read argv unlike the real tools.

Each test states what npm 11.9.0 (nopt 9.0.0, bin/npx-cli.js), pip 26.3.1 or uv 0.13.16 does,
verified from their source and by offline probes (option-tables.md R1C1-R1C11), and failed
before the fix. ADR 0008 amendment 5 records the decisions.
"""

import json
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest
from resolver_support import FakeRunner, ok

from slopguard.adapters.commands.npm_command import LOCKFILE_UNKNOWN, NO_LOCKFILE, NpmCommandParser
from slopguard.adapters.commands.npx import npx_argv
from slopguard.adapters.commands.pip_command import EXTRA_IN_FILES, PipCommandParser
from slopguard.adapters.resolvers.npm import NpmResolver
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.package import PackageRef
from slopguard.ports.parsing import InstallRequest, IssueKind
from slopguard.ports.resolving import ProcessResult

PY, JS = PyPIEcosystem(), NpmEcosystem()
PIP = PipCommandParser(PY)
NPM = NpmCommandParser(JS, PY)
A, B = "zz-slopguard-probe-a", "zz-slopguard-probe-b"
STOPS = {IssueKind.FORBIDDEN_OPTION, IssueKind.UNKNOWN_OPTION, IssueKind.UNCHECKED}
REGISTRY = "--registry=https://example.invalid/zzreg/"


def _parse(parser: NpmCommandParser | PipCommandParser, argv: Sequence[str]) -> InstallRequest:
    request = parser.parse(argv)
    assert request is not None, argv
    return request


def _names(request: InstallRequest) -> list[str]:
    return [r.name.value for r in request.requirements if r.name is not None]


def _kinds(request: InstallRequest) -> set[IssueKind]:
    return {i.kind for i in request.issues}


def _runs(argv: Sequence[str], expected: str) -> None:
    """Check the package the tool runs (probe: ENOTCACHED names it), and no other."""
    request = _parse(NPM, argv)
    assert _names(request) == [expected], request
    assert not _kinds(request) & STOPS, request.issues


# --- 1. npx drops a removed option and the word after it (npx-cli.js:16-20, 100-116) --------


@pytest.mark.parametrize("option", ["-n", "-n=x"])
def test_npx_refuses_the_options_it_removed(option: str) -> None:
    # Probe: npx -n A B -> "npx: the --n argument has been removed.", then ENOTCACHED for B.
    request = _parse(NPM, ["npx", option, A, B])
    assert IssueKind.FORBIDDEN_OPTION in _kinds(request)


# --- 2. which word npx and npm exec run (nopt Boolean branch, npx pre-scan) -----------------


def test_npx_browser_does_not_take_the_next_word() -> None:
    # npx-cli.js:28-44: browser includes Boolean, so A is the package; "--" goes before it and
    # --browser (String in its type list) takes that "--". Probe: ENOTCACHED for A.
    _runs(["npx", "--browser", A, B], A)


def test_npx_browser_lets_npm_exec_read_options_after_the_package() -> None:
    # Probe: npx --browser A --registry=URL fetched A from URL.
    request = _parse(NPM, ["npx", "--browser", A, REGISTRY])
    assert IssueKind.SOURCE in _kinds(request)
    assert _names(request) == [A]


@pytest.mark.parametrize(
    "argv",
    [
        ["npx", "--no-browser", A, B],
        ["npm", "exec", "--no-browser", A, B],
        ["npm", "exec", "--no-color", "always", B],
        ["npm", "exec", "--no-yes", "null", B],
        ["npm", "exec", "--no-depth", "3", B],
    ],
)
def test_no_key_takes_the_words_of_the_keys_type(argv: list[str]) -> None:
    # nopt-lib.js:301-305, 338-405: --no-<key> takes the Boolean branch with the key's types.
    _runs(argv, B)


@pytest.mark.parametrize("argv", [["npx", "--yes", "true", B], ["npx", "-y=true", B]])
def test_npx_switches_take_no_separate_word(argv: list[str]) -> None:
    # Probes: both fetched the package "true" (npx put "--" before it).
    _runs(argv, "true")


def test_no_node_options_with_a_value_is_forbidden_like_node_options() -> None:
    # Probe: npm config get node-options --no-node-options=--require=./zz.js -> --require=./zz.js
    request = _parse(NPM, ["npm", "install", "--no-node-options=--require=./zz.js", A])
    assert IssueKind.FORBIDDEN_OPTION in _kinds(request)


# --- 3. String options leave a dashed word alone (nopt-lib.js:279-287, 408-415) -------------


@pytest.mark.parametrize(
    "words",
    [["--pack-destination", REGISTRY], [f"--pack-destination={REGISTRY}"], [f"--tag={REGISTRY}"]],
)
def test_string_options_do_not_hide_a_registry(words: list[str]) -> None:
    # Probes: npm install --pack-destination --registry=URL A and --tag=--registry=URL A both
    # fetched A from URL.
    request = _parse(NPM, ["npm", "install", *words, A])
    assert IssueKind.SOURCE in _kinds(request), request.issues
    assert _names(request) == [A]


# --- 4. npm options that change what is resolved ---------------------------------------------


def test_npm_tag_and_before_go_to_the_resolver() -> None:
    # definitions.js:2164-2181 (defaultTag), 245-260; npm-pick-manifest lib/index.js:118-131.
    request = _parse(NPM, ["npm", "install", A, "--tag", "next", "--enjoy-by=2020-01-01"])
    assert request.resolver_options == ("--tag=next", "--before=2020-01-01")


@pytest.mark.parametrize(
    "words",
    [
        ["--no-package-lock"],
        ["--package-lock=false"],
        ["--no-shrinkwrap"],
        ["--shrinkwrap", "false"],
    ],
)
def test_npm_package_lock_false_resolves_without_the_lockfile(words: list[str]) -> None:
    request = _parse(NPM, ["npm", "install", *words])
    assert request.resolver_options == (NO_LOCKFILE,)


def test_npm_package_lock_settings_that_disagree_stop_the_install() -> None:
    request = _parse(NPM, ["npm", "install", "--no-shrinkwrap", "--package-lock", A])
    assert [i.message for i in request.issues] == [LOCKFILE_UNKNOWN]


def _lock_writer(seen: list[bool]) -> Callable[[Path], ProcessResult]:
    def write(cwd: Path) -> ProcessResult:
        seen.append((cwd / "package-lock.json").exists() or (cwd / "npm-shrinkwrap.json").exists())
        lock = {"lockfileVersion": 3, "packages": {"": {"name": "x"}}}
        (cwd / "package-lock.json").write_text(json.dumps(lock), encoding="utf-8")
        return ok('{"added": 0}')

    return write


def test_npm_resolver_forwards_options_and_drops_the_lockfiles(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    for name in ("package.json", "package-lock.json", "npm-shrinkwrap.json"):
        (project / name).write_text('{"name": "p", "lockfileVersion": 3}', encoding="utf-8")
    cli = tmp_path / "nodejs" / "node_modules" / "npm" / "bin" / "npm-cli.js"
    cli.parent.mkdir(parents=True)
    cli.write_text("// not run", encoding="utf-8")
    programs = {"npm": str(tmp_path / "nodejs" / "npm.cmd"), "node": str(tmp_path / "node.exe")}
    seen: list[bool] = []
    config = ok('{"registry": "https://registry.npmjs.org/"}')
    runner = FakeRunner([config, _lock_writer(seen)], programs)
    request = _parse(NPM, ["npm", "install", "--no-package-lock", "--tag=next"])
    NpmResolver(runner, JS, project).resolve(request, ())
    argv, _, _ = runner.calls[1]
    assert "--tag=next" in argv
    assert NO_LOCKFILE not in argv
    assert seen == [False]
    assert (project / "package-lock.json").exists()  # the user's tree is untouched


# --- 5. uv add --extra (uv-0.13.16_uv-add--help.txt:37-38; probe) ----------------------------


def test_uv_add_extra_is_part_of_each_requirement_added() -> None:
    # Probe: uv add --frozen A B --extra foo wrote A[foo] and B[foo] to pyproject.toml.
    request = _parse(PIP, ["uv", "add", A, B, "--extra", "foo", "--extra", "bar"])
    extras = [r.extras for r in request.requirements if isinstance(r, PackageRef)]
    assert extras == [("bar", "foo"), ("bar", "foo")]
    assert not request.issues


def test_uv_add_extra_with_requirement_files_or_a_bad_name_stops() -> None:
    # Probe: uv add --extra bar -r reqs.txt wrote the file's requirement as C[bar].
    with_file = _parse(PIP, ["uv", "add", "-r", "reqs.txt", "--extra", "foo"])
    assert [i.message for i in with_file.issues] == [EXTRA_IN_FILES]
    bad = _parse(PIP, ["uv", "add", A, "--extra", "-x!"])
    assert IssueKind.UNCHECKED in _kinds(bad)


# --- 6. pip --use-deprecated legacy-resolver (cmdoptions.py:1326-1337, req_command.py:222) ---


def test_pip_legacy_resolver_goes_to_the_resolver() -> None:
    request = _parse(PIP, ["pip", "install", "--use-deprecated", "legacy-resolver", A])
    assert request.resolver_options == ("--use-deprecated=legacy-resolver",)


# --- 7. options before the npm verb (options._stopping) --------------------------------------


@pytest.mark.parametrize("words", [["--save", "false"], ["--color", "always"]])
def test_npm_flag_value_before_the_verb(words: list[str]) -> None:
    # Probes: npm --save false install A and npm --color always install A fetched A.
    assert _names(_parse(NPM, ["npm", *words, "install", A])) == [A]


# --- 8. pip 26.3.1 hidden alias (pip-26.3.1_install_parser_options.json) ---------------------


def test_pip_only_dependencies_alias() -> None:
    request = _parse(PIP, ["pip", "install", "--only-dependencies", A])
    assert not _kinds(request) & STOPS
    prefix = _parse(PIP, ["pip", "install", "--only-dep", A])  # pip: ambiguous, exit 2
    assert IssueKind.UNKNOWN_OPTION in _kinds(prefix)


# --- npx pre-scan, step by step ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["-y", "cowsay", "hi"], ["--yes", "--", "cowsay", "hi"]),
        (["-p", "x", "cmd"], ["--package", "x", "--", "cmd"]),
        (["-p=x", "--shell=sh", "cmd"], ["--package=x", "--script-shell=sh", "--", "cmd"]),
        (["--no-install", "cmd"], ["--yes=false", "--", "cmd"]),
        (["-d", "cmd"], ["--loglevel", "info", "--", "cmd"]),
        (["--cache", "-x", "cmd"], ["--cache", "-x", "--", "cmd"]),
        (["--", "cmd"], ["--", "cmd"]),
    ],
)
def test_npx_argv_is_what_npm_exec_receives(argv: list[str], expected: list[str]) -> None:
    assert npx_argv(argv) == (expected, [])


# Re-check of the R1 conformance fixes: an option before the verb must not take the first
# word after it (npm reads the two sides apart), and a removed npx option at the end is refused.
@pytest.mark.parametrize(
    "argv",
    [
        ["npm", "--no-loglevel", "i", "warn"],
        ["npm", "--no-access", "install", "public"],
        ["npm", "--no-depth", "install", "3"],
        ["npm", "--no-yes", "i", "null"],
        ["npm", "--save", "install", "true"],
    ],
)
def test_an_option_before_the_verb_never_takes_a_package_after_it(argv: list[str]) -> None:
    assert NpmCommandParser(NpmEcosystem(), PyPIEcosystem()).parse(argv) is None


def test_ordinary_options_before_the_verb_still_parse() -> None:
    parser = NpmCommandParser(NpmEcosystem(), PyPIEcosystem())
    for argv in (["npm", "--color", "always", "install", "x"], ["npm", "-g", "install", "x"]):
        request = parser.parse(argv)
        assert request is not None
        assert [str(r.name) for r in request.requirements] == ["npm:x"]


@pytest.mark.parametrize("argv", [["npx", "-n"], ["npx", "-y", "--npm"], ["npx", "--prefix", "-n"]])
def test_a_removed_npx_option_at_the_end_is_refused(argv: list[str]) -> None:
    request = NpmCommandParser(NpmEcosystem(), PyPIEcosystem()).parse(argv)
    assert request is None or any(i.kind is IssueKind.FORBIDDEN_OPTION for i in request.issues)
