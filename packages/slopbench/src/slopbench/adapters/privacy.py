"""Where name-level (attacker-useful) files may be written: git-ignored places only.

Inside a git work tree the location must start at the repository root (``withheld/``, or
``disclosures/drafts/`` for drafts), because only those root-anchored directories are
git-ignored: ``docs/withheld/`` would be committed. Outside any repository (a scratch or data
disk) the components must still appear together and in order.
"""

from collections.abc import Sequence
from pathlib import Path

WITHHELD: tuple[tuple[str, ...], ...] = (("withheld",),)
DRAFTS: tuple[tuple[str, ...], ...] = (("disclosures", "drafts"), ("withheld",))


PUBLIC_README = "README.md"


def _repo_root(path: Path) -> Path | None:
    return next((p for p in (path, *path.parents) if (p / ".git").exists()), None)


def _starts_with(parts: Sequence[str], root: tuple[str, ...]) -> bool:
    """Tell whether ``parts`` lie strictly inside ``root`` (its committed README excluded).

    ``withheld`` itself (``withheld/*`` ignores only its contents) and the README that
    ``.gitignore`` re-includes are not private, so name-level data may never go there.
    """
    inside = len(parts) > len(root) and tuple(parts[: len(root)]) == root
    return inside and tuple(parts[len(root) :]) != (PUBLIC_README,)


def is_private_location(path: Path, roots: tuple[tuple[str, ...], ...]) -> bool:
    resolved = path.resolve()
    repo = _repo_root(resolved)
    if repo is not None:
        relative = resolved.relative_to(repo).parts
        return any(_starts_with(relative, root) for root in roots)
    parts = resolved.parts
    return any(_starts_with(parts[i:], root) for root in roots for i in range(len(parts)))


def require_private(path: Path, roots: tuple[tuple[str, ...], ...]) -> None:
    if not is_private_location(path, roots):
        allowed = " or ".join("/".join(r) + "/" for r in roots)
        msg = f"refusing to write name-level data to {path}: only under {allowed} (ADR 0007)"
        raise ValueError(msg)
