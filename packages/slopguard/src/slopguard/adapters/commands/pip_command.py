"""pip, pip3, ``python -m pip``, ``uv pip install`` and ``uv add``, read with the R1 tables.

Syntax and option sets follow the tools' own ``--help`` (docs/verification/option-tables.md);
anything the tables do not know is an issue, never guessed.
"""

import re
from collections.abc import Sequence
from dataclasses import replace
from pathlib import PurePath

from slopguard.adapters.commands.options import (
    Occurrence,
    OptionKind,
    OptionTable,
    ParsedArgs,
    Role,
    find_verb,
    option_issues,
    parse_options,
)
from slopguard.adapters.commands.tables.pip import PIP_GENERAL, PIP_INSTALL
from slopguard.adapters.commands.tables.uv import UV_ADD, UV_GLOBAL, UV_PIP, UV_PIP_INSTALL
from slopguard.adapters.parsing.argv import program_name
from slopguard.adapters.parsing.pep508 import parse_requirement
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.package import DirectKind, DirectReference, PackageRef, Requirement, Source
from slopguard.ports.parsing import InstallRequest, ParseIssue

_PIP = re.compile(r"^pip(?:3(?:\.\d+)?)?$")
_PYTHON = re.compile(r"^(?:python|py)(?:3(?:\.\d+)?)?$")
# ``uv add`` also syncs the whole project, so its manifests are read when present.
UV_PROJECT = ("pyproject.toml", "uv.lock")
PROJECT_ISSUE = "the command works on another project or workspace member, which is not read"
SOURCE_BUILD_ISSUE = "forces source builds, whose build steps resolver mode cannot check"
_NO_BINARY_NONE = frozenset({":none:"})
# uv picks the format of a ``-r`` file by its name (pyproject.toml, any other .toml as pylock,
# setup.py/.cfg, .py and .pyw scripts in any case, environment.yml); every other name is a
# requirements file. pip reads every ``-r`` file as one (option-tables.md, BR1-BR2, BR9).
_UV_OWN_FORMAT = re.compile(r"(?:\.toml|\.pyw?|^setup\.cfg|^environment\.yml)$", re.IGNORECASE)
# ``uv add --extra X`` enables X on every requirement it adds, those of ``-r`` files included
# (probe, option-tables.md R1C7); only the command line's are rewritten here.
EXTRA_IN_FILES = "uv add --extra also applies to the -r files' requirements, read here without it"
_EXTRA_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")
_MAX_EXTRA = 200  # PackageRef refuses extras of 256 characters or more


def _after_verb(
    tokens: Sequence[str], before: OptionTable, verb: str
) -> tuple[ParsedArgs, list[str]] | None:
    """Return the options before ``verb`` and the tokens after it, if ``verb`` comes first."""
    index, head = find_verb(tokens, before)
    if index is None or tokens[index] != verb:
        return None
    return head, list(tokens[index + 1 :])


type _Found = tuple[str, OptionTable, list[ParsedArgs], list[str]]


def _pip(rest: list[str]) -> _Found | None:
    found = _after_verb(rest, PIP_GENERAL, "install")
    return None if found is None else ("pip", PIP_INSTALL, [found[0]], found[1])


def _uv(rest: list[str]) -> _Found | None:
    """``uv [global] add ...`` or ``uv [global] pip [global] install ...``."""
    if (added := _after_verb(rest, UV_GLOBAL, "add")) is not None:
        return "uv", UV_ADD, [added[0]], added[1]
    after_pip = _after_verb(rest, UV_GLOBAL, "pip")
    if after_pip is None:
        return None
    installed = _after_verb(after_pip[1], UV_PIP, "install")
    if installed is None:
        return None
    return "uv", UV_PIP_INSTALL, [after_pip[0], installed[0]], installed[1]


def _program(argv: Sequence[str]) -> tuple[str, ...]:
    """Return the words that start the tool, as typed: ``pip3``, ``python -m pip``, ``uv``."""
    if _PYTHON.fullmatch(program_name(argv[0])) and list(argv[1:3]) == ["-m", "pip"]:
        return tuple(argv[:3])
    return (argv[0],)


def _locate(argv: Sequence[str]) -> _Found | None:
    """Return (tool, table, options before the verb, tokens after it), or None."""
    if not argv:
        return None
    program, rest = program_name(argv[0]), list(argv[1:])
    if _PYTHON.fullmatch(program) and rest[:2] == ["-m", "pip"]:
        program, rest = "pip", rest[2:]
    if _PIP.fullmatch(program):
        return _pip(rest)
    return _uv(rest) if program == "uv" else None


def _group_manifests(parsed: Sequence[ParsedArgs]) -> tuple[str, ...]:
    """``--group [path:]name`` installs a dependency group from that pyproject.toml."""
    groups = (v for p in parsed for v in p.values(Role.GROUP))
    return tuple(dict.fromkeys(g.rpartition(":")[0] or "pyproject.toml" for g in groups))


def _forces_build(occurrence: Occurrence) -> bool:
    """``--no-binary`` with anything but ``:none:`` (uv add's flag form always)."""
    spec = occurrence.spec
    if spec.role is not Role.SOURCE_BUILD:
        return False
    return not spec.takes_value or set((occurrence.value or "").split(",")) != _NO_BINARY_NONE


def _describe(occurrence: Occurrence) -> ParseIssue | None:
    spec = occurrence.spec
    moved = spec.role in {Role.PROJECT, Role.WORKSPACE}
    if spec.kind is OptionKind.TARGET and moved:
        return ParseIssue("argv", f"{PROJECT_ISSUE} ({occurrence.typed})")
    if _forces_build(occurrence):
        return ParseIssue("argv", f"{occurrence.typed} {SOURCE_BUILD_ISSUE}")
    return None


def _values(parsed: Sequence[ParsedArgs], role: Role) -> tuple[str, ...]:
    return tuple(v for p in parsed for v in p.values(role))


def _requirement_files(tool: str, paths: Sequence[str]) -> tuple[str, ...]:
    """Return the ``-r`` files the tool reads as requirements files whatever their name."""
    if tool == "pip":
        return tuple(paths)
    return tuple(p for p in paths if not _UV_OWN_FORMAT.search(PurePath(p).name))


def _with_extras(
    named: list[Requirement | ParseIssue], every: Sequence[ParsedArgs]
) -> list[Requirement | ParseIssue]:
    """``uv add --extra X``: each package named on the command line is added as ``name[X]``."""
    extras = _values(every, Role.EXTRA)
    if not extras:
        return named
    issues = [ParseIssue("argv", EXTRA_IN_FILES)] if _values(every, Role.REQUIREMENTS) else []
    if bad := [e for e in extras if not _EXTRA_NAME.fullmatch(e) or len(e) > _MAX_EXTRA]:
        return [*named, *issues, ParseIssue("argv", f"--extra {bad[0][:60]!r} is not an extra")]
    added = [
        replace(r, extras=tuple(sorted({*r.extras, *extras}))) if isinstance(r, PackageRef) else r
        for r in named
    ]
    return [*added, *issues]


def _options(parsed: Sequence[ParsedArgs], role: Role) -> tuple[str, ...]:
    """Options with ``role``, as ``--name`` or ``--name=value`` (resolver mode passes them on)."""
    found = (o for p in parsed for o in p.occurrences if o.spec.role is role)
    return tuple(o.typed if o.value is None else f"{o.typed}={o.value}" for o in found)


class PipCommandParser:
    """Implements InstallCommandParser for pip-compatible installers."""

    def __init__(self, pypi: Ecosystem) -> None:
        self._pypi = pypi

    def _named(self, parsed: ParsedArgs) -> list[Requirement | ParseIssue]:
        # pip and uv install names given after "--" too
        names = (*parsed.positionals, *parsed.after_terminator)
        return [parse_requirement(a, Source.INSTALL_COMMAND, self._pypi) for a in names]

    def _editables(self, parsed: Sequence[ParsedArgs]) -> list[Requirement | ParseIssue]:
        out: list[Requirement | ParseIssue] = []
        for target in _values(parsed, Role.EDITABLE):
            requirement = parse_requirement(target, Source.INSTALL_COMMAND, self._pypi)
            if isinstance(requirement, DirectReference | ParseIssue):
                out.append(requirement)
            else:  # "-e name" is not valid pip syntax; treat as a local path
                out.append(
                    DirectReference(self._pypi.id, DirectKind.PATH, target, Source.INSTALL_COMMAND)
                )
        return out

    def parse(self, argv: Sequence[str]) -> InstallRequest | None:
        found = _locate(argv)
        if found is None:
            return None
        tool, table, head, tail = found
        every = [*head, parse_options(tail, table)]
        adding = table is UV_ADD
        named = self._named(every[-1])
        parsed = (_with_extras(named, every) if adding else named) + self._editables(every)
        files = _values(every, Role.REQUIREMENTS)
        return InstallRequest(
            tool=tool,
            ecosystem=self._pypi.id,
            requirements=tuple(p for p in parsed if not isinstance(p, ParseIssue)),
            manifest_files=files + _group_manifests(every),
            issues=_issues(parsed, every),
            # ``uv add`` also syncs the project; with no package it is a usage error in uv.
            optional_manifests=UV_PROJECT if adding and named else (),
            constraint_files=_values(every, Role.CONSTRAINTS),
            requirement_files=_requirement_files(tool, files),
            build_constraint_files=_values(every, Role.BUILD_CONSTRAINTS),
            resolver_options=_options(every, Role.RESOLUTION),
            program=_program(argv),
            # ``uv add`` resolves a lockfile, never the installed environment (R2-r2-3).
            follows_installed=not adding,
            environment_options=_options(every, Role.ENVIRONMENT),
        )


def _issues(
    parsed: Sequence[Requirement | ParseIssue], every: Sequence[ParsedArgs]
) -> tuple[ParseIssue, ...]:
    issues = [p for p in parsed if isinstance(p, ParseIssue)]
    return (*issues, *(i for p in every for i in option_issues(p, _describe)))
