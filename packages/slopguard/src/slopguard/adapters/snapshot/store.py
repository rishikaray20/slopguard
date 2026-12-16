"""Registry name snapshot in SQLite (ADR 0002, ADR 0004).

PyPI: one request to the Simple API JSON index returns every project name (verified: about
969k names, about 10.5 MB gzip). Names are display names and are normalised before storage.
npm: no single-request listing exists, so the npm snapshot is partial (``complete = 0``) and
absence from it is never treated as non-existence.

Point lookups go through the primary key, so the CLI does not pay to load about a million
names at start-up. ``preload`` loads an ecosystem into an in-memory set for bulk work
(campaign, evaluation).
"""

import gzip
import hashlib
import json
import sqlite3
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from slopguard.adapters.http.fetcher import HttpFetcher
from slopguard.adapters.http.history_codec import EdgeModel
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.registry import RegistrySnapshot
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


class _Project(EdgeModel):
    name: str


class _SimpleIndex(EdgeModel):
    projects: list[_Project]


class SqliteNameSnapshot:
    """Implements KnownNames."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._db = connection
        self._db.executescript(_SCHEMA)
        self._loaded: dict[EcosystemId, frozenset[str]] = {}

    def contains(self, name: PackageName) -> bool:
        preloaded = self._loaded.get(name.ecosystem)
        if preloaded is not None:
            return name.value in preloaded
        row = self._db.execute(
            "SELECT 1 FROM names WHERE ecosystem = ? AND name = ?",
            (str(name.ecosystem), name.value),
        ).fetchone()
        return row is not None

    def covers(self, ecosystem: EcosystemId) -> bool:
        row = self._db.execute(
            "SELECT complete FROM snapshots WHERE ecosystem = ?", (str(ecosystem),)
        ).fetchone()
        return bool(row and row[0])

    def preload(self, ecosystem: EcosystemId) -> None:
        rows = self._db.execute("SELECT name FROM names WHERE ecosystem = ?", (str(ecosystem),))
        self._loaded[ecosystem] = frozenset(row[0] for row in rows)

    def metadata(self, ecosystem: EcosystemId) -> RegistrySnapshot | None:
        row = self._db.execute(
            "SELECT taken_at, source, count FROM snapshots WHERE ecosystem = ?", (str(ecosystem),)
        ).fetchone()
        if row is None:
            return None
        return RegistrySnapshot(ecosystem, datetime.fromisoformat(row[0]), row[1], row[2])

    def replace(
        self, snapshot: RegistrySnapshot, names: Iterable[PackageName], *, complete: bool
    ) -> None:
        eco = str(snapshot.ecosystem)
        with self._db:
            self._db.execute("BEGIN")
            self._db.execute("DELETE FROM names WHERE ecosystem = ?", (eco,))
            self._db.executemany(
                "INSERT OR IGNORE INTO names VALUES (?, ?)", ((eco, n.value) for n in names)
            )
            count = self._db.execute("SELECT count(*) FROM names WHERE ecosystem = ?", (eco,))
            total = count.fetchone()[0]
            self._db.execute(
                "INSERT OR REPLACE INTO snapshots VALUES (?, ?, ?, ?, ?)",
                (eco, snapshot.taken_at.isoformat(), snapshot.source, total, int(complete)),
            )
        self._loaded.pop(snapshot.ecosystem, None)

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
        manifest = {
            "ecosystem": str(ecosystem),
            "taken_at": meta.taken_at.isoformat(),
            "source": meta.source,
            "count": meta.name_count,
            "complete": self.covers(ecosystem),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        (directory / f"{stem}.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return target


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
