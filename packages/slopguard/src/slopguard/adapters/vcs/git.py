"""Read manifests at a git revision (diff mode, lockfile history). No shell; inputs validated."""

import re
import shutil
import subprocess
from collections.abc import Iterable, Sequence
from pathlib import Path, PurePosixPath

from slopguard.domain.names import PackageName
from slopguard.ports.parsing import ManifestParser

_REVISION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/~^@{}-]{0,199}$")
MAX_BYTES = 16 * 1024 * 1024
TIMEOUT_SECONDS = 15


def valid_revision(revision: str) -> bool:
    return bool(_REVISION.fullmatch(revision)) and ".." not in revision


def _safe_path(path: str) -> str | None:
    posix = PurePosixPath(path.replace("\\", "/"))
    if posix.is_absolute() or ".." in posix.parts or not posix.parts:
        return None
    return str(posix)


def _git(repo: Path, *args: str) -> bytes | None:
    git = shutil.which("git")
    if git is None:
        return None
    completed = subprocess.run(  # noqa: S603 - fixed argv; callers validate revision and path
        [git, "--no-pager", "-C", str(repo), *args],
        capture_output=True,
        timeout=TIMEOUT_SECONDS,
        check=False,
    )
    if completed.returncode != 0 or len(completed.stdout) > MAX_BYTES:
        return None
    return completed.stdout


def revision_exists(repo: Path, revision: str) -> bool:
    if not valid_revision(revision):
        return False
    return _git(repo, "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}") is not None


def git_show(repo: Path, revision: str, path: str) -> str | None:
    """Return the file's text at ``revision``, or None when it is absent or git is unavailable."""
    relative = _safe_path(path)
    if relative is None or not valid_revision(revision):
        return None
    output = _git(repo, "show", f"{revision}:{relative}")
    return None if output is None else output.decode("utf-8", errors="replace")


def names_at(
    repo: Path, revision: str, paths: Iterable[str], parsers: Sequence[ManifestParser]
) -> frozenset[PackageName]:
    names: set[PackageName] = set()
    for path in paths:
        parser = next((p for p in parsers if p.handles(path)), None)
        text = git_show(repo, revision, path) if parser else None
        if parser is not None and text is not None:
            names.update(r.name for r in parser.parse(path, text).requirements if r.name)
    return frozenset(names)


class GitLockfileHistory:
    """Implements LockfileHistory: names the project's manifests had at a revision (HEAD)."""

    def __init__(self, names: frozenset[PackageName] | None) -> None:
        self._names = names

    def seen_before(self, name: PackageName) -> bool | None:
        return None if self._names is None else name in self._names
