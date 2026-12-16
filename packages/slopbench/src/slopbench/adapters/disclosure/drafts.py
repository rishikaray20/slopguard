"""Write disclosure drafts to disk. Only to git-ignored places; never anywhere else.

Live campaigns write to ``disclosures/drafts/``; synthetic (fake) campaigns write a dry run
under ``withheld/``. Nothing here sends anything (section 2 rule 8).
"""

import json
import re
from collections.abc import Mapping
from pathlib import Path

ALLOWED_ROOTS = (("disclosures", "drafts"), ("withheld",))
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


def _allowed(directory: Path) -> bool:
    parts = directory.resolve().parts
    return any(
        all(p in parts for p in root) and parts.index(root[0]) + len(root) <= len(parts)
        for root in ALLOWED_ROOTS
    )


def draft_dir_name(ecosystem: str, name: str) -> str:
    """Return a file-system-safe directory name (npm scopes included)."""
    return _UNSAFE.sub("_", f"{ecosystem}-{name.replace('/', '__')}")[:120]


def write_draft(directory: Path, folder: str, osv: Mapping[str, object], report: str) -> Path:
    if not _allowed(directory):
        msg = "disclosure drafts may only be written under disclosures/drafts/ or withheld/"
        raise ValueError(msg)
    target = directory / _UNSAFE.sub("_", folder)
    target.mkdir(parents=True, exist_ok=True)
    (target / "osv-draft.json").write_text(
        json.dumps(osv, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (target / "registry-report.md").write_text(report, encoding="utf-8", newline="\n")
    return target


def write_index(directory: Path, rows: list[tuple[str, str, str]]) -> Path:
    """Local index of drafts (category, package, folder); git-ignored with the drafts."""
    lines = [
        "# Disclosure drafts (NOT SENT)",
        "",
        "| Category | Package | Folder |",
        "|---|---|---|",
    ]
    lines += [f"| {c} | {p} | {f} |" for c, p, f in rows]
    path = directory / "INDEX.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path
