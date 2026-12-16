"""pip, pip3, ``python -m pip``, ``uv pip install`` and ``uv add``.

Syntax follows docs/verification/installers.md.
"""

import re
from collections.abc import Sequence

from slopguard.adapters.parsing.argv import SplitArgs, program_name, split_args
from slopguard.adapters.parsing.pep508 import parse_requirement
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.package import DirectKind, DirectReference, Requirement, Source
from slopguard.ports.parsing import InstallRequest, ParseIssue

_PIP = re.compile(r"^pip(?:3(?:\.\d+)?)?$")
_PYTHON = re.compile(r"^(?:python|py)(?:3(?:\.\d+)?)?$")
VALUE_OPTIONS = frozenset(
    {
        "-r", "--requirement", "-c", "--constraint", "-e", "--editable", "-i", "--index-url",
        "--extra-index-url", "-f", "--find-links", "-t", "--target", "--prefix", "--root",
        "--src", "--platform", "--python-version", "--implementation", "--abi",
        "--upgrade-strategy", "--progress-bar", "--report", "--log", "--cache-dir", "--proxy",
        "--timeout", "--retries", "--trusted-host", "--cert", "--client-cert",
        "--exists-action", "--no-binary", "--only-binary", "--config-settings", "-C",
        "--global-option", "--group", "--python", "-p", "--uploaded-prior-to",
        "--requirements-from-script", "--index", "--default-index", "--extra", "--optional",
        "--package", "--directory", "--project", "--with", "--resolution", "--prerelease",
        "--build-constraint", "--overrides", "--exclude-newer",
    }
)  # fmt: skip
CUSTOM_INDEX = ("-i", "--index-url", "--extra-index-url", "--index", "--default-index", "-f")
MANIFEST_OPTIONS = ("-r", "--requirement", "--requirements-from-script")


def _uv_install_args(rest: list[str]) -> list[str] | None:
    """Return args after ``uv pip install`` / ``uv add``, or None for other uv verbs."""
    if rest[:2] == ["pip", "install"]:
        return rest[2:]
    if rest[:1] == ["add"]:
        return rest[1:]
    return None


def _install_args(argv: Sequence[str]) -> tuple[str, Sequence[str]] | None:
    """Return (tool, args after the install verb) or None when argv is not an install."""
    if not argv:
        return None
    program = program_name(argv[0])
    rest = list(argv[1:])
    if _PYTHON.fullmatch(program) and rest[:2] == ["-m", "pip"]:
        program, rest = "pip", rest[2:]
    if _PIP.fullmatch(program) and rest[:1] == ["install"]:
        return "pip", rest[1:]
    if program != "uv":
        return None
    uv_args = _uv_install_args(rest)
    return None if uv_args is None else ("uv", uv_args)


def _editables(split: SplitArgs, pypi: Ecosystem) -> list[Requirement | ParseIssue]:
    out: list[Requirement | ParseIssue] = []
    for target in split.values("-e", "--editable"):
        parsed = parse_requirement(target, Source.INSTALL_COMMAND, pypi)
        if isinstance(parsed, DirectReference | ParseIssue):
            out.append(parsed)
        else:  # "-e name" is not valid pip syntax; treat as a local path
            out.append(DirectReference(pypi.id, DirectKind.PATH, target, Source.INSTALL_COMMAND))
    return out


class PipCommandParser:
    """Implements InstallCommandParser for pip-compatible installers."""

    def __init__(self, pypi: Ecosystem) -> None:
        self._pypi = pypi

    def parse(self, argv: Sequence[str]) -> InstallRequest | None:
        found = _install_args(argv)
        if found is None:
            return None
        tool, args = found
        split = split_args(args, VALUE_OPTIONS)
        parsed = [
            parse_requirement(a, Source.INSTALL_COMMAND, self._pypi) for a in split.positionals
        ]
        parsed += _editables(split, self._pypi)
        issues = [p for p in parsed if isinstance(p, ParseIssue)]
        if split.has(*CUSTOM_INDEX):
            issues.append(
                ParseIssue("argv", "custom index or find-links: names may not come from PyPI")
            )
        return InstallRequest(
            tool=tool,
            ecosystem=self._pypi.id,
            requirements=tuple(p for p in parsed if not isinstance(p, ParseIssue)),
            manifest_files=split.values(*MANIFEST_OPTIONS),
            issues=tuple(issues),
        )
