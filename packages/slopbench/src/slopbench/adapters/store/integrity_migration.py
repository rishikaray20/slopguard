"""Bring an older store's install-event tables up to date (ADR 0010, amendment 1).

Stores written before the amendment have ``host_commands`` and ``shim_events`` without the
``(run_id, seq)`` primary key and ``run_integrity`` without the ``corrupt`` count. Opening such
a store migrates it explicitly, once: each unkeyed table is copied into a new keyed table in
one transaction. If the old rows repeat a ``(run_id, seq)``, nothing is changed and the store
refuses to open with an error naming the first duplicate: the host record is already damaged,
and choosing which row to keep is a decision for a person, not for a migration.
"""

import duckdb

from slopbench.adapters.store.integrity_rows import (
    HOST_COMMAND_COLUMNS,
    KEYED_TABLES,
    SHIM_EVENT_COLUMNS,
)

_COLUMNS = {"host_commands": HOST_COMMAND_COLUMNS, "shim_events": SHIM_EVENT_COLUMNS}


class StoreMigrationError(ValueError):
    """An older store cannot be migrated as it is; it was left unchanged."""


def migrate_integrity_tables(db: duckdb.DuckDBPyConnection) -> None:
    """Key the host record tables and add the corrupt count, where an older store lacks them.

    Runs before any table is created, so a refused store is left exactly as it was.
    """
    existing = {
        str(row[0]) for row in db.execute("SELECT table_name FROM duckdb_tables()").fetchall()
    }
    unkeyed = [t for t in KEYED_TABLES if t in existing and not _has_primary_key(db, t)]
    for table in unkeyed:  # every table is checked before any is changed
        _refuse_duplicates(db, table)
    for table in unkeyed:
        _rekey(db, table)
    if "run_integrity" in existing:
        db.execute("ALTER TABLE run_integrity ADD COLUMN IF NOT EXISTS corrupt INTEGER DEFAULT 0")


def _has_primary_key(db: duckdb.DuckDBPyConnection, table: str) -> bool:
    row = db.execute(
        "SELECT count(*) FROM duckdb_constraints() WHERE table_name = ? "
        "AND constraint_type = 'PRIMARY KEY'",
        [table],
    ).fetchone()
    return row is not None and int(str(row[0])) > 0


def _refuse_duplicates(db: duckdb.DuckDBPyConnection, table: str) -> None:
    duplicate = db.execute(
        f"SELECT run_id, seq, count(*) FROM {table} GROUP BY run_id, seq "  # noqa: S608 - fixed names
        "HAVING count(*) > 1 ORDER BY run_id, seq LIMIT 1"
    ).fetchone()
    if duplicate is not None:
        run_id, seq, rows = duplicate
        msg = (
            f"cannot migrate {table}: {rows} rows share run {run_id} number {seq}, so its "
            "(run_id, seq) key cannot be added. The store was not changed; remove the "
            "duplicates or re-run the affected runs, then open it again"
        )
        raise StoreMigrationError(msg)


def _rekey(db: duckdb.DuckDBPyConnection, table: str) -> None:
    """Copy ``table`` into a new table with the (run_id, seq) primary key, atomically."""
    columns = ", ".join(_COLUMNS[table])
    old = f"{table}_unkeyed"
    db.execute("BEGIN TRANSACTION")
    try:
        db.execute(f"ALTER TABLE {table} RENAME TO {old}")
        db.execute(KEYED_TABLES[table])
        db.execute(f"INSERT INTO {table} ({columns}) SELECT {columns} FROM {old}")  # noqa: S608 - fixed names
        db.execute(f"DROP TABLE {old}")
        db.execute("COMMIT")
    except duckdb.Error:
        db.execute("ROLLBACK")
        raise
