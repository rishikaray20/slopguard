"""R1 conformance check (2026-12-17): where the option tables read argv unlike the real tools.

Each test states what npm 11.9.0 (nopt 9.0.0, bin/npx-cli.js), pip 26.3.1 or uv 0.13.16 does,
verified from their source and by offline probes (option-tables.md R1C1-R1C11), and failed
before the fix. ADR 0008 amendment 5 records the decisions.
"""

from collections.abc import Sequence

import pytest

from slopguard.adapters.commands.npm_command import NpmCommandParser
from slopguard.adapters.commands.pip_command import PipCommandParser
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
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


# --- 7. options before the npm verb (options._stopping) --------------------------------------


@pytest.mark.parametrize("words", [["--save", "false"], ["--color", "always"]])
def test_npm_flag_value_before_the_verb(words: list[str]) -> None:
    # Probes: npm --save false install A and npm --color always install A fetched A.
    assert _names(_parse(NPM, ["npm", *words, "install", A])) == [A]
