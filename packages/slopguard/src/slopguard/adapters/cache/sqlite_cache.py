"""SQLite metadata cache (ADR 0002): WAL mode, point lookups, fetch time on every row."""

import sqlite3
from datetime import datetime
from pathlib import Path

from slopguard.ports.storage import CachedEntry

_SCHEMA = """
CREATE TABLE IF NOT EXISTS metadata (
    namespace  TEXT NOT NULL,
    key        TEXT NOT NULL,
    found      INTEGER NOT NULL,
    payload    TEXT NOT NULL,
    etag       TEXT,
    fetched_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    PRIMARY KEY (namespace, key)
) WITHOUT ROWID;
"""


def connect(path: Path | str) -> sqlite3.Connection:
    """Open (creating if needed) a cache database tuned for small concurrent reads."""
    if isinstance(path, Path):
        path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=NORMAL")
    connection.execute("PRAGMA busy_timeout=5000")
    return connection


class SqliteMetadataCache:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._db = connection
        self._db.executescript(_SCHEMA)

    def get(self, namespace: str, key: str) -> CachedEntry | None:
        row = self._db.execute(
            "SELECT found, payload, etag, fetched_at, expires_at FROM metadata "
            "WHERE namespace = ? AND key = ?",
            (namespace, key),
        ).fetchone()
        if row is None:
            return None
        found, payload, etag, fetched, expires = row
        return CachedEntry(
            namespace,
            key,
            bool(found),
            payload,
            etag,
            datetime.fromisoformat(fetched),
            datetime.fromisoformat(expires),
        )

    def put(self, entry: CachedEntry) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO metadata VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                entry.namespace,
                entry.key,
                int(entry.found),
                entry.payload,
                entry.etag,
                entry.fetched_at.isoformat(),
                entry.expires_at.isoformat(),
            ),
        )
