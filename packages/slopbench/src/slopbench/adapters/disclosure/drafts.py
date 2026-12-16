"""Write disclosure drafts to disk. Only to git-ignored places; never anywhere else.

Live campaigns write to ``disclosures/drafts/``; synthetic (fake) campaigns write a dry run
under ``withheld/``. Nothing here sends anything (section 2 rule 8).
"""

import json
import re
from collections.abc import Mapping
from pathlib import Path

from slopbench.adapters.privacy import DRAFTS, require_private

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


INDEX_NAME = "INDEX.md"


def draft_dir_name(ecosystem: str, name: str) -> str:
    """Return a file-system-safe directory name (npm scopes included)."""
    return _UNSAFE.sub("_", f"{ecosystem}-{name.replace('/', '__')}")[:120]


def write_draft(directory: Path, folder: str, osv: Mapping[str, object], report: str) -> Path:
    target = directory / _UNSAFE.sub("_", folder)
    require_private(target, DRAFTS)
    if target.resolve().parent != directory.resolve():  # a planted symlink must not redirect it
        msg = f"refusing to write a draft through a link: {target}"
        raise ValueError(msg)
    target.mkdir(parents=True, exist_ok=True)
    (target / "osv-draft.json").write_text(
        json.dumps(osv, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (target / "registry-report.md").write_text(report, encoding="utf-8", newline="\n")
    return target


def write_index(directory: Path, rows: list[tuple[str, str, str]]) -> Path:
    """Local index of drafts (category, package, folder); git-ignored with the drafts."""
    require_private(directory / INDEX_NAME, DRAFTS)  # it names packages too
    lines = [
        "# Disclosure drafts (NOT SENT)",
        "",
        "| Category | Package | Folder |",
        "|---|---|---|",
    ]
    lines += [f"| {c} | {p} | {f} |" for c, p, f in rows]
    path = directory / INDEX_NAME
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path
