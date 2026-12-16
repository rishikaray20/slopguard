"""pip, pip3, ``python -m pip``, ``uv pip install`` and ``uv add``.

Syntax follows docs/verification/installers.md.
"""

import re
from collections.abc import Sequence

from slopguard.adapters.parsing.argv import (
    SplitArgs,
    expand_combined,
    program_name,
    split_args,
    verb_index,
)
from slopguard.adapters.parsing.pep508 import parse_requirement
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.package import DirectKind, DirectReference, Requirement, Source
from slopguard.ports.parsing import InstallRequest, ParseIssue

_PIP = re.compile(r"^pip(?:3(?:\.\d+)?)?$")
_PYTHON = re.compile(r"^(?:python|py)(?:3(?:\.\d+)?)?$")

# pip (optparse): every option of ``pip install`` plus the general options, so an abbreviated
# long option (``--extra-index=URL`` means ``--extra-index-url``) can be expanded the way pip
# expands it, and anything unknown or ambiguous refused. A flag listed as taking a value when
# it does not would swallow a package name, so each list is per tool.
PIP_VALUE = frozenset(
    {
        "-r", "--requirement", "-c", "--constraint", "-e", "--editable", "-t", "--target",
        "--platform", "--python-version", "--implementation", "--abi", "--root", "--prefix",
        "--src", "--upgrade-strategy", "-C", "--config-settings", "--global-option",
        "--no-binary", "--only-binary", "--progress-bar", "--root-user-action", "--report",
        "--group", "-i", "--index-url", "--extra-index-url", "-f", "--find-links",
        "--build-constraint", "--python", "--log", "--keyring-provider", "--proxy", "--retries",
        "--timeout", "--exists-action", "--trusted-host", "--cert", "--client-cert",
        "--cache-dir", "--use-feature", "--use-deprecated", "--resume-retries",
        "--uploaded-prior-to",
    }
)  # fmt: skip
PIP_FLAGS = frozenset(
    {
        "--no-deps", "--pre", "--dry-run", "--user", "--upgrade", "--force-reinstall",
        "--ignore-installed", "--ignore-requires-python", "--no-build-isolation",
        "--use-pep517", "--no-use-pep517", "--check-build-dependencies",
        "--break-system-packages", "--compile", "--no-compile", "--no-warn-script-location",
        "--no-warn-conflicts", "--prefer-binary", "--require-hashes", "--no-clean", "--no-index",
        "--help", "--debug", "--isolated", "--require-virtualenv", "--verbose", "--version",
        "--quiet", "--no-input", "--no-cache-dir", "--disable-pip-version-check", "--no-color",
    }
)  # fmt: skip
PIP_LONG = frozenset(o for o in PIP_VALUE | PIP_FLAGS if o.startswith("--"))
# uv (clap): no abbreviations; unknown flags are errors in uv itself, and read as boolean here.
UV_COMMON_VALUE = frozenset(
    {
        "-r", "--requirement", "--requirements", "-i", "--index-url", "--extra-index-url",
        "--index", "--default-index", "-f", "--find-links", "--index-strategy",
        "--keyring-provider", "--resolution", "--prerelease", "--fork-strategy",
        "--exclude-newer", "-C", "--config-setting", "--config-settings", "-p", "--python",
        "-P", "--upgrade-package", "--reinstall-package", "--refresh-package", "--link-mode",
        "--cache-dir", "--config-file", "--directory", "--project", "--color",
        "--python-preference", "--allow-insecure-host",
    }
)  # fmt: skip
UV_PIP_VALUE = UV_COMMON_VALUE | {
    "-e", "--editable", "-c", "--constraint", "--constraints", "--override", "--overrides",
    "--build-constraint", "--build-constraints", "--no-binary", "--only-binary", "-t",
    "--target", "--prefix", "--python-version", "--python-platform", "--extra", "--group",
    "--torch-backend", "--no-build-isolation-package",
}  # fmt: skip
# ``uv add``: ``--editable`` and ``--no-binary`` are boolean here (``--no-binary-package``
# takes the value); ``--group``/``--optional`` name the group the package is added to.
UV_ADD_VALUE = UV_COMMON_VALUE | {
    "-m", "--marker", "--optional", "--group", "--rev", "--tag", "--branch", "--extra",
    "-c", "--constraint", "--constraints",
    "--package", "--script", "--no-binary-package", "--no-build-package", "--bounds",
}  # fmt: skip
VALUES = {
    ("pip", "install"): PIP_VALUE,
    ("uv", "install"): UV_PIP_VALUE,
    ("uv", "add"): UV_ADD_VALUE,
}
CUSTOM_INDEX = (
    "-i", "--index-url", "--extra-index-url", "--index", "--default-index", "-f", "--find-links",
    "--config-file",
)  # fmt: skip
MANIFEST_OPTIONS = ("-r", "--requirement", "--requirements")
# ``uv add`` also syncs the whole project, so its manifests are read when present.
UV_PROJECT = ("pyproject.toml", "uv.lock")
UNKNOWN_PIP_OPTION = "unrecognised or ambiguous pip option (pip may read it as another option)"


def _expand_pip_long(args: Sequence[str]) -> tuple[list[str], list[ParseIssue]]:
    """Expand unique abbreviations of pip's long options, as optparse does.

    ``--extra=URL`` becomes ``--extra-index-url=URL``; an option that matches no known option,
    or several, is a parse issue (pip would reject it or read it as something unchecked).
    """
    out: list[str] = []
    issues: list[ParseIssue] = []
    for position, arg in enumerate(args):
        if arg == "--":
            return [*out, *args[position:]], issues
        name, sep, value = arg.partition("=")
        if not name.startswith("--") or name in PIP_LONG:
            out.append(arg)
            continue
        candidates = [o for o in PIP_LONG if o.startswith(name)]
        if len(candidates) != 1:
            issues.append(ParseIssue("argv", UNKNOWN_PIP_OPTION))
            candidates = [name]
        out.append(candidates[0] + sep + value)
    return out, issues


def _after_verb(rest: list[str], verb: str, values: frozenset[str]) -> list[str] | None:
    """Return ``rest`` minus its verb if the first positional is ``verb`` (options are kept)."""
    index = verb_index(rest, values)
    if index is None or rest[index] != verb:
        return None
    return rest[:index] + rest[index + 1 :]


def _uv_install_args(rest: list[str]) -> tuple[str, list[str]] | None:
    """Return (verb, args) for ``uv [opts] pip [opts] install`` / ``uv [opts] add``."""
    if (added := _after_verb(rest, "add", UV_COMMON_VALUE)) is not None:
        return "add", added
    after_pip = _after_verb(rest, "pip", UV_COMMON_VALUE)
    installed = None if after_pip is None else _after_verb(after_pip, "install", UV_PIP_VALUE)
    return None if installed is None else ("install", installed)


type _Found = tuple[str, str, Sequence[str], list[ParseIssue]]


def _install_args(argv: Sequence[str]) -> _Found | None:
    """Return (tool, verb, args without the verb, issues) or None if argv is no install."""
    if not argv:
        return None
    program = program_name(argv[0])
    rest = list(argv[1:])
    if _PYTHON.fullmatch(program) and rest[:2] == ["-m", "pip"]:
        program, rest = "pip", rest[2:]
    if _PIP.fullmatch(program):
        expanded, issues = _expand_pip_long(expand_combined(rest, PIP_VALUE))
        args = _after_verb(expanded, "install", PIP_VALUE)
        return None if args is None else ("pip", "install", args, issues)
    if program != "uv":
        return None
    found = _uv_install_args(expand_combined(rest, UV_PIP_VALUE | UV_ADD_VALUE))
    return None if found is None else ("uv", *found, [])


def _group_manifests(split: SplitArgs) -> tuple[str, ...]:
    """``--group [path:]name`` installs a dependency group from that pyproject.toml."""
    paths = (g.rpartition(":")[0] or "pyproject.toml" for g in split.values("--group"))
    return tuple(dict.fromkeys(paths))


def _editables(split: SplitArgs, pypi: Ecosystem) -> list[Requirement | ParseIssue]:
    out: list[Requirement | ParseIssue] = []
    for target in split.values("-e", "--editable"):
        parsed = parse_requirement(target, Source.INSTALL_COMMAND, pypi)
        if isinstance(parsed, DirectReference | ParseIssue):
            out.append(parsed)
        else:  # "-e name" is not valid pip syntax; treat as a local path
            out.append(DirectReference(pypi.id, DirectKind.PATH, target, Source.INSTALL_COMMAND))
    return out


def _option_issues(tool: str, split: SplitArgs) -> list[ParseIssue]:
    """Options that make the install fetch from, or act on, something not checked here."""
    issues: list[ParseIssue] = []
    if split.has(*CUSTOM_INDEX):
        issues.append(ParseIssue("argv", "custom index or config: names may not come from PyPI"))
    if tool == "uv" and split.has("--directory", "--project"):
        issues.append(ParseIssue("argv", "uv works on another project directory, not read"))
    return issues


class PipCommandParser:
    """Implements InstallCommandParser for pip-compatible installers."""

    def __init__(self, pypi: Ecosystem) -> None:
        self._pypi = pypi

    def _requirements(
        self, split: SplitArgs, *, with_editables: bool
    ) -> list[Requirement | ParseIssue]:
        # pip and uv install names given after "--" too
        names = (*split.positionals, *split.after_terminator)
        parsed = [parse_requirement(a, Source.INSTALL_COMMAND, self._pypi) for a in names]
        return parsed + (_editables(split, self._pypi) if with_editables else [])

    def parse(self, argv: Sequence[str]) -> InstallRequest | None:
        found = _install_args(argv)
        if found is None:
            return None
        tool, verb, args, issues = found
        split = split_args(args, VALUES[tool, verb])
        parsed = self._requirements(split, with_editables=verb != "add")
        issues += [p for p in parsed if isinstance(p, ParseIssue)]
        issues += _option_issues(tool, split)
        groups = _group_manifests(split) if verb == "install" else ()
        # ``uv add`` with no package is a usage error in uv; nothing of the project is synced.
        project = UV_PROJECT if verb == "add" and parsed else ()
        return InstallRequest(
            tool=tool,
            ecosystem=self._pypi.id,
            requirements=tuple(p for p in parsed if not isinstance(p, ParseIssue)),
            manifest_files=(*split.values(*MANIFEST_OPTIONS), *groups),
            issues=tuple(issues),
            optional_manifests=project,
        )
