"""R1 conformance check (2026-12-17): where the option tables read argv unlike the real tools.

Each test states what npm 11.9.0 (nopt 9.0.0, bin/npx-cli.js), pip 26.3.1 or uv 0.13.16 does,
verified from their source and by offline probes (option-tables.md R1C1-R1C11), and failed
before the fix. ADR 0008 amendment 5 records the decisions.
"""

from collections.abc import Sequence

import pytest

from slopguard.adapters.commands.npm_command import NpmCommandParser
from slopguard.adapters.commands.pip_command import EXTRA_IN_FILES, PipCommandParser
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.package import PackageRef
from slopguard.ports.parsing import InstallRequest, IssueKind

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
