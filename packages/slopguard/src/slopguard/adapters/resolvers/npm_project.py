"""Copy only an npm project's manifests into a throwaway directory for lock-only resolution."""

import json
import shutil
from pathlib import Path

PROJECT_FILES = ("package.json", "package-lock.json", "npm-shrinkwrap.json", ".npmrc")
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_MEMBERS = 500


def copy_project(project: Path, work: Path) -> bool:
    """Copy the manifests (and workspace members' package.json); False when that is unsafe."""
    if not _copy_files(project, work, PROJECT_FILES):
        return False
    manifest = work / "package.json"
    members = _workspace_members(project, manifest) if manifest.is_file() else []
    if members is None:
        return False
    return all(_copy_files(project, work, (m,)) for m in members)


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


def _workspace_members(project: Path, manifest: Path) -> list[str] | None:
    """Relative paths of the members' package.json files, or None for unsafe patterns."""
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    patterns = _patterns(data.get("workspaces") if isinstance(data, dict) else None)
    if patterns is None:
        return None
    found: list[str] = []
    for pattern in patterns:
        found += [
            path.relative_to(project).as_posix()
            for path in sorted(project.glob(f"{pattern.rstrip('/')}/package.json"))
            if "node_modules" not in path.parts
        ]
    return sorted(set(found)) if len(found) <= MAX_MEMBERS else None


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
