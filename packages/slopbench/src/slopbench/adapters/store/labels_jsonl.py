"""Labelled-set persistence, restricted to the git-ignored ``withheld/`` directory.

The full set lists hallucinated names that may be unregistered, which is an attacker target
list (section 2 rule 9). Only the aggregate summary may be published.
"""

import json
from collections.abc import Iterable, Mapping
from pathlib import Path

from slopbench.domain.labels import LabelledName, Split, Stratum
from slopguard.domain.names import EcosystemId, PackageName

WITHHELD_DIR = "withheld"


def _require_withheld(path: Path) -> None:
    if WITHHELD_DIR not in path.resolve().parts:
        msg = f"name lists may only be written under a {WITHHELD_DIR}/ directory"
        raise ValueError(msg)


def write_withheld_rows(path: Path, rows: Iterable[Mapping[str, object]]) -> int:
    """Write name-level rows (an attacker target list) under ``withheld/`` only (ADR 0007)."""
    _require_withheld(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(dict(r), sort_keys=True) + "\n" for r in rows]
    path.write_text("".join(lines), encoding="utf-8")
    return len(lines)


def write_labelled_set(path: Path, labelled: Iterable[LabelledName]) -> int:
    rows = [
        {"ecosystem": str(i.name.ecosystem), "name": i.name.value, "stratum": i.stratum.value,
         "split": i.split.value, "group": i.group}
        for i in labelled
    ]  # fmt: skip
    return write_withheld_rows(path, rows)


def read_labelled_set(path: Path) -> list[LabelledName]:
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        name = PackageName(EcosystemId(row["ecosystem"]), row["name"])
        items.append(LabelledName(name, Stratum(row["stratum"]), Split(row["split"]), row["group"]))
    return items


def write_summary(path: Path, counts: Mapping[tuple[Stratum, Split], int]) -> None:
    """Aggregate counts per stratum and split: safe to publish."""
    path.parent.mkdir(parents=True, exist_ok=True)
    table = {f"{stratum.value}/{split.value}": n for (stratum, split), n in sorted(counts.items())}
    path.write_text(json.dumps(table, indent=2, sort_keys=True) + "\n", encoding="utf-8")
