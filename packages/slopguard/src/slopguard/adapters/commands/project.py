"""Find the project files an install will read, the way npm, yarn, pnpm and uv find them.

These tools do not stop at the current directory: ``npm install`` in ``proj/sub`` installs
``proj/package.json``, and ``uv add`` works on the nearest ``pyproject.toml``. A local path
(``pip install .``, ``npm install ./lib``) installs that project's own dependencies too.
Whatever cannot be read this way (workspace members without a lockfile, a setup.py-only
project) becomes an issue, so the wrapper refuses rather than installs unchecked names.
"""

import json
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from slopguard.domain.package import DirectKind, DirectReference, Requirement
from slopguard.ports.parsing import ParseIssue

_CAP = 4 * 1024 * 1024
_LOCKFILES = frozenset(
    {"package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "uv.lock"}
)
_PROJECT_FILES = ("pyproject.toml", "package.json")
WORKSPACE_ISSUE = "workspace members are only checked through a lockfile, and there is none"
SETUP_PY_ISSUE = "a local project without pyproject.toml: its dependencies are not read"


@dataclass(frozen=True, slots=True)
class ProjectFiles:
    paths: tuple[str, ...]
    issues: tuple[ParseIssue, ...]


def _text(path: Path) -> str | None:
    try:
        with path.open("rb") as handle:
            return handle.read(_CAP).decode("utf-8", errors="replace")
    except OSError:
        return None


def _json_has(path: Path, key: str) -> bool:
    text = _text(path)
    try:
        data = json.loads(text) if text is not None else None
    except (ValueError, RecursionError):
        return False
    return isinstance(data, dict) and key in data


def _uv_workspace(path: Path) -> bool:
    text = _text(path)
    try:
        data = tomllib.loads(text) if text is not None else {}
    except (tomllib.TOMLDecodeError, RecursionError):
        return False
    tool = data.get("tool")
    uv = tool.get("uv") if isinstance(tool, dict) else None
    return isinstance(uv, dict) and "workspace" in uv


def _declares_workspace(directory: Path) -> bool:
    return (
        (directory / "pnpm-workspace.yaml").is_file()
        or _json_has(directory / "package.json", "workspaces")
        or _uv_workspace(directory / "pyproject.toml")
    )


def project_root(cwd: Path, marker: str) -> Path | None:
    """Return the nearest directory, from ``cwd`` upwards, that holds ``marker``."""
    return next((d for d in (cwd, *cwd.parents) if (d / marker).is_file()), None)


def implicit_files(optional: Sequence[str], cwd: Path) -> ProjectFiles:
    """Resolve a tool's implicit manifests (``package.json`` + lockfile) in its project root."""
    if not optional:
        return ProjectFiles((), ())
    root = project_root(cwd, optional[0])
    if root is None:
        return ProjectFiles((), ())
    present = [root / name for name in optional if (root / name).is_file()]
    locked = any(p.name in _LOCKFILES for p in present)
    issues = (
        () if locked or not _declares_workspace(root) else (ParseIssue(str(root), WORKSPACE_ISSUE),)
    )
    return ProjectFiles(tuple(str(p) for p in present), issues)


def _local_directory(requirement: Requirement, cwd: Path) -> Path | None:
    if not isinstance(requirement, DirectReference) or requirement.kind is not DirectKind.PATH:
        return None
    directory = cwd / requirement.target.removeprefix("file:")
    return directory if directory.is_dir() else None


def local_project_files(requirements: Sequence[Requirement], cwd: Path) -> ProjectFiles:
    """For each local directory being installed, its pyproject.toml or package.json."""
    paths: list[str] = []
    issues: list[ParseIssue] = []
    for directory in filter(None, (_local_directory(r, cwd) for r in requirements)):
        found = [directory / n for n in _PROJECT_FILES if (directory / n).is_file()]
        paths += [str(p) for p in found]
        if not found and any((directory / n).is_file() for n in ("setup.py", "setup.cfg")):
            issues.append(ParseIssue(str(directory), SETUP_PY_ISSUE))
    return ProjectFiles(tuple(paths), tuple(issues))
