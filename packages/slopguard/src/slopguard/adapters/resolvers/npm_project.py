"""Find the npm project the way npm does and copy its manifests into a throwaway directory.

npm works from its local prefix: the nearest folder, from the current one upwards, holding
package.json or node_modules (@npmcli/config ``loadLocalPrefix``); from inside a workspace
member it works from the workspace root (the resolver asks npm itself which one).

npm reads the root package.json, the package.json of each workspace member and of each local
folder dependency. Without workspaces nothing else is read, so nothing is walked. With them,
every package.json below the root is copied (whatever glob syntax names the members), except
under node_modules and dot-folders that no workspace pattern names (map-workspaces: glob with
``dot: false``, ``**/node_modules/**`` ignored); a manifest name is matched case-insensitively,
as npm finds ``Package.json`` on Windows. Local folder dependencies inside the project are
copied too. A symlinked package.json, two manifests whose names differ only in case, too many
files or folders, a linked folder the walk would enter, or a workspace pattern that leaves the
project makes the copy unsafe, and resolution then fails closed.

The copy never holds node_modules. npm reads that tree only when it has no lockfile to build
from (arborist ``loadActual``), so the resolver also tells whether npm would load a lockfile
and whether node_modules holds a package (bypass review R2-r2-2).
"""

import json
import os
import re
import shutil
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path, PurePosixPath

from slopguard.adapters.parsing.npm_manifest import dependency_specs, override_specs
from slopguard.adapters.parsing.npm_spec import spec_kind
from slopguard.domain.package import DirectKind

PROJECT_FILES = ("package.json", "package-lock.json", "npm-shrinkwrap.json", ".npmrc")
LOCKFILES = ("npm-shrinkwrap.json", "package-lock.json")  # in the order npm reads them
_BOM = "\ufeff"  # npm's JSON reader drops a leading byte order mark
MANIFEST = "package.json"
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_MEMBERS = 500  # package.json files below the root
MAX_FOLDERS = 20_000
_TARBALL = (".tgz", ".tar.gz", ".tar")
_GLOB_MAGIC = re.compile(r"[*?\[\]{}()!+@|]")
_DOT_START = re.compile(r"(?:^|[{,(|])\.")


def local_prefix(cwd: Path) -> Path:
    """Return npm's local prefix: the nearest folder with package.json or node_modules, or cwd."""
    marked = (d for d in (cwd, *cwd.parents) if _is_project(d))
    return next(marked, cwd)


def _is_project(directory: Path) -> bool:
    return (directory / MANIFEST).is_file() or (directory / "node_modules").is_dir()


def _json_file(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    except (OSError, ValueError, RecursionError):
        return None


def _workspaces(data: object) -> object:
    return data.get("workspaces") if isinstance(data, dict) else None


def copy_project(project: Path, work: Path) -> list[str] | None:
    """Copy the manifests npm reads; return the package.json files copied.

    None when the copy would be unsafe or incomplete.
    """
    if not _copy_files(project, work, PROJECT_FILES):
        return None
    if not (work / MANIFEST).is_file():
        return []
    data = _json_file(work / MANIFEST)
    patterns = _patterns(_workspaces(data)) if isinstance(data, dict) else None
    if patterns is None:
        return None
    members = _Walk(project, _dot_folders(patterns)).run() if patterns else []
    if members is None or not _copy_files(project, work, tuple(members)):
        return None
    return _LocalTargets(project, work).add([MANIFEST, *members])


def lockfile_loads(project: Path) -> bool:
    """Tell whether npm would build its ideal tree from a lockfile (resolvers.md BN24).

    arborist reads npm-shrinkwrap.json if it is not empty, else package-lock.json; one that
    does not parse leaves npm with no lockfile. Anything but a JSON object (a merge conflict
    npm would mend, invalid UTF-8) counts as none here, which is stricter than npm.
    """
    for name in LOCKFILES:
        text = _lock_text(project / name)
        if text is None:
            return False
        if text:
            return _is_json_object(text.removeprefix(_BOM))
    return False


def _lock_text(path: Path) -> str | None:
    """Return a lockfile's text, '' when there is none, None when it cannot be read."""
    if not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None


def _is_json_object(text: str) -> bool:
    try:
        return isinstance(json.loads(text), dict)
    except (ValueError, RecursionError):
        return False


def installed_tree(project: Path, manifests: Sequence[str]) -> bool:
    """Tell whether a node_modules folder npm's actual tree reads holds a package (BN25).

    Without a lockfile, arborist ``loadActual`` reads node_modules beside the root and each
    workspace member or linked folder, every entry except names starting with a dot (also
    inside a scope folder). An unreadable node_modules counts (fail closed).
    """
    folders = {project, *((project / m).parent for m in manifests)}
    return any(_holds_packages(folder / "node_modules") for folder in folders)


def _holds_packages(folder: Path, *, scope: bool = False) -> bool:
    if not folder.is_dir():
        return False
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return True
    return any(_is_package_entry(e, scope=scope) for e in entries)


def _is_package_entry(entry: os.DirEntry[str], *, scope: bool) -> bool:
    if entry.name.startswith("."):
        return False
    if scope or not entry.name.startswith("@"):
        return True
    return _holds_packages(Path(entry.path), scope=True)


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


def _dot_folders(patterns: Sequence[str]) -> Callable[[str], bool]:
    """Tell which dot-folders a workspace pattern may name, so the walk must enter them.

    npm's glob matches a dot-folder only where a pattern segment starts with a dot; a segment
    that is a glob and holds a dot anywhere (``.*``, ``{.a,b}``, ``[.]a``) may name any of them.
    """
    segments = _segments(patterns)
    if any(_dotted_glob(s) for s in segments):
        return lambda _: True
    named = {s.lower() for s in segments if _DOT_START.search(s)}
    return lambda name: name.lower() in named


def _segments(patterns: Sequence[str]) -> list[str]:
    return [s for p in patterns for s in re.split(r"[/\\]", p) if s not in {".", ".."}]


def _dotted_glob(segment: str) -> bool:
    """Tell whether a glob holds a dot anywhere (``.*``, ``[.]x``, ``{.a,b}``): it may match one."""
    return "." in segment and _GLOB_MAGIC.search(segment) is not None


class _Walk:
    """Lists package.json files below the root, without following links into other folders."""

    def __init__(self, root: Path, dot_named: Callable[[str], bool]) -> None:
        self._root = root
        self._dot_named = dot_named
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
        if sum(e.name.lower() == MANIFEST for e in entries) > 1:
            return None  # package.json and Package.json: which one npm reads depends on the disk
        below: list[Path] = []
        return below if all(self._take(e, directory, below) for e in entries) else None

    def _take(self, entry: os.DirEntry[str], directory: Path, below: list[Path]) -> bool:
        """Note a folder to walk or a package.json to copy; False when the entry is unsafe."""
        if entry.is_symlink() or entry.is_junction():
            return self._linked(entry)
        if entry.is_dir(follow_symlinks=False):
            if not self._skipped(entry.name):
                below.append(Path(entry.path))
        elif entry.name.lower() == MANIFEST and directory != self._root:
            self._found.append(Path(entry.path).relative_to(self._root).as_posix())
        return True

    def _skipped(self, name: str) -> bool:
        return name == "node_modules" or (name.startswith(".") and not self._dot_named(name))

    def _linked(self, entry: os.DirEntry[str]) -> bool:
        """Tell whether a link is safe to leave out of the copy (never one the walk enters)."""
        if entry.name.lower() == MANIFEST:
            return False
        return not entry.is_dir() or self._skipped(entry.name)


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


class _LocalTargets:
    """Copies the package.json of local folder dependencies inside the project, transitively.

    npm reads a ``file:`` folder's package.json and resolves its dependencies (resolvers.md
    BN14). A folder outside the project is not copied: npm in the copy then fails, closed.
    """

    def __init__(self, project: Path, work: Path) -> None:
        self._project = project.resolve()
        self._source = project
        self._work = work

    def add(self, manifests: list[str]) -> list[str] | None:
        found, pending = list(manifests), list(manifests)
        while pending:
            for target in self._targets(pending.pop()):
                if target in found:
                    continue
                if len(found) > MAX_MEMBERS or not _copy_files(self._source, self._work, (target,)):
                    return None
                found.append(target)
                pending.append(target)
        return found

    def _targets(self, manifest: str) -> Iterator[str]:
        """Yield the package.json of each local folder ``manifest`` depends on (relative)."""
        data = _json_file(self._work / manifest)
        folder = (self._source / manifest).parent
        for _, spec in local_dependencies_of(data):
            target = _folder_path(spec)
            found = self._inside(folder / target) if target is not None else None
            if found is not None:
                yield found

    def _inside(self, folder: Path) -> str | None:
        resolved = folder.resolve()
        if not resolved.is_relative_to(self._project) or not (resolved / MANIFEST).is_file():
            return None
        return (PurePosixPath(resolved.relative_to(self._project).as_posix()) / MANIFEST).as_posix()


def _folder_path(spec: str) -> str | None:
    """Return the folder a local spec names (``file:``/``link:`` dropped); None for a tarball."""
    text = spec.strip()
    for prefix in ("file:", "link:"):
        if text.lower().startswith(prefix):
            text = text[len(prefix) :]
    return None if not text or text.lower().endswith(_TARBALL) else text


def local_dependencies_of(data: object) -> list[tuple[str, str]]:
    """``(name, spec)`` of each dependency or override npm would take from a local source."""
    if not isinstance(data, dict):
        return []
    overrides = [(n, s) for n, s in override_specs(data) if n is not None]
    return [(n, s) for n, s in [*dependency_specs(data), *overrides] if _is_local(s)]


def local_dependencies(work: Path, manifests: Sequence[str]) -> list[tuple[str, str]]:
    """``(name, spec)`` of each dependency npm would take from a local folder or tarball."""
    return [pair for m in manifests for pair in local_dependencies_of(_json_file(work / m))]


def _is_local(spec: str) -> bool:
    return spec_kind(spec.strip()) is DirectKind.PATH
