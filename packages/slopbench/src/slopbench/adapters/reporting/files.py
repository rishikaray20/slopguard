"""Read and write report artifacts. The metrics document is aggregate-only (ADR 0007)."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import cast

from slopbench.ports.report import ReportDoc

SCHEMA_VERSION = 2
MAX_DOCUMENT_BYTES = 16 * 1024 * 1024


def write_document(path: Path, doc: ReportDoc) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def read_document(path: Path) -> ReportDoc:
    if path.stat().st_size > MAX_DOCUMENT_BYTES:
        msg = f"{path} is larger than {MAX_DOCUMENT_BYTES} bytes"
        raise ValueError(msg)
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("schema_version") != SCHEMA_VERSION:
        msg = f"{path} is not a schema_version {SCHEMA_VERSION} metrics document"
        raise ValueError(msg)
    return cast("ReportDoc", raw)


def write_texts(directory: Path, files: Mapping[str, str]) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name, text in sorted(files.items()):
        target = directory / Path(name).name  # renderer-chosen names; never a path from data
        target.write_text(text, encoding="utf-8", newline="\n")
        written.append(target)
    return written
