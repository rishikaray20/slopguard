"""Registry name snapshot in SQLite (ADR 0002, ADR 0004).

PyPI: one request to the Simple API JSON index returns every project name (verified: about
969k names, about 10.5 MB gzip), so the PyPI snapshot is complete. Names are display names and
are normalised before storage.
npm: no single-request listing exists, so the npm snapshot is partial (popularity seeds) and
absence from it is never treated as non-existence (``SnapshotCompleteness.existence``). Its
metadata records the registry's own count as an estimated denominator for the coverage share.

Point lookups go through the primary key, so the CLI does not pay to load about a million
names at start-up. ``export`` writes the dated, reproducible name list that ships with the
dataset (``slopguard export-snapshot``).
"""

import gzip
import hashlib
import json
import sqlite3
from collections.abc import Iterable, Sequence
from datetime import datetime
from pathlib import Path

from slopguard.adapters.http.fetcher import HttpFetcher
from slopguard.adapters.http.history_codec import EdgeModel
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.registry import (
    COVERAGE_LABEL,
    Existence,
    RegistrySnapshot,
    RegistryTotal,
    SnapshotCompleteness,
)
from slopguard.ports.registry import SourceUnavailableError

SIMPLE_INDEX_URL = "https://pypi.org/simple/"
SIMPLE_JSON = "application/vnd.pypi.simple.v1+json"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS names (
    ecosystem TEXT NOT NULL,
    name      TEXT NOT NULL,
    PRIMARY KEY (ecosystem, name)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS snapshots (
    ecosystem TEXT PRIMARY KEY,
    taken_at  TEXT NOT NULL,
    source    TEXT NOT NULL,
    count     INTEGER NOT NULL,
    complete  INTEGER NOT NULL
);
"""
# Added for coverage metadata (ADR 0004); older databases gain them on open.
_ADDED_COLUMNS = (("completeness", "TEXT"), ("total", "INTEGER"), ("total_basis", "TEXT"))
_SNAPSHOT_COLUMNS = "ecosystem, taken_at, source, count, complete, completeness, total, total_basis"


class _Project(EdgeModel):
    name: str


class _SimpleIndex(EdgeModel):
    projects: list[_Project]


def _completeness(stored: str | None, complete: int) -> SnapshotCompleteness:
    """Rows written before the column existed fall back to the old flag; unknown text is PARTIAL."""
    if stored is None:
        return SnapshotCompleteness.COMPLETE if complete else SnapshotCompleteness.PARTIAL
    try:
        return SnapshotCompleteness(stored)
    except ValueError:
        return SnapshotCompleteness.PARTIAL


def _snapshot(
    row: tuple[str, str, str, int, int, str | None, int | None, str | None],
) -> RegistrySnapshot:
    eco, taken_at, source, count, complete, completeness, total, basis = row
    return RegistrySnapshot(
        EcosystemId(eco),
        datetime.fromisoformat(taken_at),
        source,
        count,
        completeness=_completeness(completeness, complete),
        total=_total(total, basis),
    )


def _total(count: int | None, basis: str | None) -> RegistryTotal | None:
    """Rebuild a stored denominator; None when missing or unusable (coverage is then unknown)."""
    if count is None or count <= 0 or not basis:
        return None
    return RegistryTotal(count, basis)


class SqliteNameSnapshot:
    """Implements KnownNames and SnapshotCatalog."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._db = connection
        self._db.executescript(_SCHEMA)
        present = {row[1] for row in self._db.execute("PRAGMA table_info(snapshots)")}
        for column, kind in _ADDED_COLUMNS:
            if column not in present:
                self._db.execute(f"ALTER TABLE snapshots ADD COLUMN {column} {kind}")

    def contains(self, name: PackageName) -> bool:
        row = self._db.execute(
            "SELECT 1 FROM names WHERE ecosystem = ? AND name = ?",
            (str(name.ecosystem), name.value),
        ).fetchone()
        return row is not None

    def completeness(self, ecosystem: EcosystemId) -> SnapshotCompleteness:
        meta = self.metadata(ecosystem)
        return SnapshotCompleteness.PARTIAL if meta is None else meta.completeness

    def existence(self, name: PackageName) -> Existence:
        return self.completeness(name.ecosystem).existence(listed=self.contains(name))

    def metadata(self, ecosystem: EcosystemId) -> RegistrySnapshot | None:
        row = self._db.execute(
            f"SELECT {_SNAPSHOT_COLUMNS} FROM snapshots WHERE ecosystem = ?",  # noqa: S608 - constant
            (str(ecosystem),),
        ).fetchone()
        return None if row is None else _snapshot(row)

    def snapshots(self) -> Sequence[RegistrySnapshot]:
        rows = self._db.execute(f"SELECT {_SNAPSHOT_COLUMNS} FROM snapshots ORDER BY ecosystem")  # noqa: S608 - constant
        return [_snapshot(row) for row in rows]

    def replace(self, snapshot: RegistrySnapshot, names: Iterable[PackageName]) -> None:
        eco = str(snapshot.ecosystem)
        total = snapshot.total
        with self._db:
            self._db.execute("BEGIN")
            self._db.execute("DELETE FROM names WHERE ecosystem = ?", (eco,))
            self._db.executemany(
                "INSERT OR IGNORE INTO names VALUES (?, ?)", ((eco, n.value) for n in names)
            )
            count = self._db.execute("SELECT count(*) FROM names WHERE ecosystem = ?", (eco,))
            self._db.execute(
                f"INSERT OR REPLACE INTO snapshots ({_SNAPSHOT_COLUMNS}) "  # noqa: S608 - constant
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    eco, snapshot.taken_at.isoformat(), snapshot.source, count.fetchone()[0],
                    int(snapshot.completeness is SnapshotCompleteness.COMPLETE),
                    snapshot.completeness.value,
                    total.count if total else None, total.basis if total else None,
                ),
            )  # fmt: skip

    def export(self, ecosystem: EcosystemId, directory: Path) -> Path:
        """Write a dated, gzip-compressed, sorted name list plus a manifest with its sha256."""
        meta = self.metadata(ecosystem)
        if meta is None:
            msg = f"no snapshot for {ecosystem}"
            raise SourceUnavailableError(msg)
        directory.mkdir(parents=True, exist_ok=True)
        stem = f"snapshot-{ecosystem}-{meta.taken_at.date().isoformat()}"
        rows = self._db.execute(
            "SELECT name FROM names WHERE ecosystem = ? ORDER BY name", (str(ecosystem),)
        )
        data = "".join(f"{row[0]}\n" for row in rows).encode()
        target = directory / f"{stem}.txt.gz"
        target.write_bytes(gzip.compress(data, mtime=0))
        manifest = _manifest(meta) | {"sha256": hashlib.sha256(data).hexdigest()}
        (directory / f"{stem}.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return target


def _manifest(meta: RegistrySnapshot) -> dict[str, object]:
    """Snapshot metadata as written next to the exported name list."""
    total = meta.total
    return {
        "ecosystem": str(meta.ecosystem),
        "taken_at": meta.taken_at.isoformat(),
        "source": meta.source,
        "count": meta.name_count,
        "complete": meta.completeness is SnapshotCompleteness.COMPLETE,
        "completeness": meta.completeness.value,
        "coverage": None
        if total is None
        else {
            "names": meta.name_count,
            "estimated_total": total.count,
            "basis": total.basis,
            "share": meta.coverage_share,
            "label": COVERAGE_LABEL,
        },
    }


def parse_simple_index(body: object, ecosystem: Ecosystem) -> list[PackageName]:
    index = _SimpleIndex.model_validate(body)
    return [ecosystem.name(p.name) for p in index.projects if ecosystem.is_valid(p.name)]


async def fetch_pypi_names(
    fetcher: HttpFetcher, ecosystem: Ecosystem, url: str = SIMPLE_INDEX_URL
) -> list[PackageName]:
    """Fetch every PyPI project name in one request."""
    reply = await fetcher.get(url, headers={"Accept": SIMPLE_JSON})
    if reply.status != 200:  # noqa: PLR2004 - HTTP OK
        msg = f"PyPI simple index answered HTTP {reply.status}"
        raise SourceUnavailableError(msg)
    return parse_simple_index(reply.json(), ecosystem)
