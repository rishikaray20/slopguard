"""Find the npm project the way npm does and copy its manifests into a throwaway directory.

npm works from its local prefix: the nearest folder, from the current one upwards, holding
package.json or node_modules (@npmcli/config ``loadLocalPrefix``); from inside a workspace
member it works from the workspace root. Every package.json below the root is copied, so
workspace members (whatever glob syntax names them) and local ``file:`` folders are seen by
npm in the copy as they are in the project. node_modules and .git are skipped; a symlinked
package.json, too many files or folders, or a workspace pattern that leaves the project makes
the copy unsafe, and resolution then fails closed.
"""

import json
import os
import shutil
from collections.abc import Callable, Sequence
from pathlib import Path

from slopguard.adapters.parsing.npm_spec import spec_kind
from slopguard.domain.package import DirectKind

PROJECT_FILES = ("package.json", "package-lock.json", "npm-shrinkwrap.json", ".npmrc")
DEPENDENCY_KEYS = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_MEMBERS = 500  # package.json files below the root
MAX_FOLDERS = 20_000
_SKIPPED = frozenset({"node_modules", ".git"})


def local_prefix(cwd: Path) -> Path:
    """Return npm's local prefix: the nearest folder with package.json or node_modules, or cwd."""
    marked = (d for d in (cwd, *cwd.parents) if _is_project(d))
    return next(marked, cwd)


def _is_project(directory: Path) -> bool:
    return (directory / "package.json").is_file() or (directory / "node_modules").is_dir()


def workspace_root(prefix: Path) -> Path | None:
    """Return the one folder above ``prefix`` that declares workspaces; None for none or several.

    npm picks the nearest one whose workspaces include ``prefix``; slopguard does not expand
    the globs, so it accepts only a single candidate.
    """
    found = [d for d in prefix.parents if _workspaces(_json_file(d / "package.json"))]
    return found[0] if len(found) == 1 else None


def _json_file(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    except (OSError, ValueError, RecursionError):
        return None


def _workspaces(data: object) -> object:
    return data.get("workspaces") if isinstance(data, dict) else None


def copy_project(project: Path, work: Path) -> list[str] | None:
    """Copy the manifests and every package.json below; return the package.json files copied.

    None when the copy would be unsafe or incomplete.
    """
    if not _copy_files(project, work, PROJECT_FILES):
        return None
    if not (work / "package.json").is_file():
        return []
    data = _json_file(work / "package.json")
    patterns = _patterns(_workspaces(data)) if isinstance(data, dict) else None
    members = _Walk(project, _skippable(patterns)).run() if patterns is not None else None
    if members is None or not _copy_files(project, work, tuple(members)):
        return None
    return ["package.json", *members]


def _copy_files(project: Path, work: Path, names: tuple[str, ...]) -> bool:
    for name in names:
        source = project / name
        if source.is_symlink() or (source.exists() and not source.is_file()):
            return False
        if not source.exists():
            continue
        if source.stat().st_size > MAX_FILE_BYTES:
            return False
        target = work / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    return True


def _skippable(patterns: Sequence[str]) -> Callable[[str], bool]:
    """Tell which linked folders the copy may leave out.

    Without workspaces npm reads no package.json through a folder link (a ``file:`` folder is
    unresolved anyway). With them, a member reached through a link would be missing from the
    copy, so the walk fails; except below a dot-folder (a ``.venv``), which npm's glob
    (``dot: false``) matches only when a pattern names it, so only while no pattern has a dot.
    """
    if not patterns:
        return lambda _: True
    dotted = any("." in p for p in patterns)
    return lambda path: not dotted and any(part.startswith(".") for part in path.split("/"))


class _Walk:
    """Lists package.json files below the root, without following links into other folders."""

    def __init__(self, root: Path, skippable: Callable[[str], bool]) -> None:
        self._root = root
        self._skippable = skippable
        self._found: list[str] = []

    def run(self) -> list[str] | None:
        pending, folders = [self._root], 0
        while pending:
            folders += 1
            below = self._visit(pending.pop()) if folders <= MAX_FOLDERS else None
            if below is None or len(self._found) > MAX_MEMBERS:
                return None
            pending += below
        return sorted(self._found)

    def _visit(self, directory: Path) -> list[Path] | None:
        try:
            entries = sorted(os.scandir(directory), key=lambda e: e.name)
        except OSError:
            return None
        below: list[Path] = []
        return below if all(self._take(e, directory, below) for e in entries) else None

    def _take(self, entry: os.DirEntry[str], directory: Path, below: list[Path]) -> bool:
        """Note a folder to walk or a package.json to copy; False when the entry is unsafe."""
        if entry.is_symlink() or entry.is_junction():
            return self._linked(entry)
        if entry.is_dir(follow_symlinks=False):
            if entry.name not in _SKIPPED:
                below.append(Path(entry.path))
        elif entry.name == "package.json" and directory != self._root:
            self._found.append(Path(entry.path).relative_to(self._root).as_posix())
        return True

    def _linked(self, entry: os.DirEntry[str]) -> bool:
        """Tell whether a link is safe to leave out of the copy."""
        if entry.name == "package.json":
            return False
        if not entry.is_dir() or entry.name in _SKIPPED:
            return True
        return self._skippable(Path(entry.path).relative_to(self._root).as_posix())


def _patterns(workspaces: object) -> list[str] | None:
    """Return the workspace globs (a list or ``{"packages": [...]}``); None if unsafe."""
    if isinstance(workspaces, dict):
        workspaces = workspaces.get("packages", [])
    if workspaces is None:
        return []
    if not isinstance(workspaces, list) or not all(isinstance(p, str) for p in workspaces):
        return None
    return None if any(_escapes(p) for p in workspaces) else workspaces


def _escapes(pattern: str) -> bool:
    """Tell whether a pattern could reach outside the project (absolute, a drive, ``..``)."""
    return pattern.startswith(("/", "\\")) or ".." in pattern or ":" in pattern


def local_dependencies(work: Path, manifests: Sequence[str]) -> list[tuple[str, str]]:
    """``(name, spec)`` of each dependency npm would take from a local folder or tarball."""
    found: list[tuple[str, str]] = []
    for manifest in manifests:
        data = _json_file(work / manifest)
        sections = [data.get(k) for k in DEPENDENCY_KEYS] if isinstance(data, dict) else []
        for section in sections:
            if isinstance(section, dict):
                found += [(str(n), s) for n, s in section.items() if _is_local(s)]
    return found


def _is_local(spec: object) -> bool:
    return isinstance(spec, str) and spec_kind(spec.strip()) is DirectKind.PATH
