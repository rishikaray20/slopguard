"""Bring an older store's install-event tables up to date (ADR 0010, amendment 1).

Stores written before the amendment have ``host_commands`` and ``shim_events`` without the
``(run_id, seq)`` primary key, ``shim_events`` without ``window_changed`` and ``run_integrity``
without the ``corrupt`` count; stores written before amendment 2 have ``host_commands`` without
``direct_refs`` (left NULL: the host did not record them, and the cross-check skips that
comparison). Opening such a store migrates it explicitly, once.

Every unkeyed table is checked first. If a row has no run id or number, or two rows share a
``(run_id, seq)``, nothing is changed and the store refuses to open with an error naming the
first such row: the host record is already damaged, and choosing what to keep is a decision
for a person, not for a migration. Then all tables are migrated in one transaction (amendment
2), so a failure part-way leaves the store exactly as it was.
"""

import duckdb

from slopbench.adapters.store.integrity_rows import KEYED_TABLES

# The columns as ADR 0010 first created the tables; newer columns take their defaults.
_V1_COLUMNS = {
    "host_commands": ("run_id", "seq", "argv", "tool", "refused", "answers"),
    "shim_events": (
        "run_id", "seq", "received_at", "command_seq", "malformed", "tool", "argv",
        "requirements", "outcome", "exit_code", "raw",
    ),
}  # fmt: skip
# Columns added after a table was first created, with what older rows get.
_ADDED_COLUMNS = (
    ("shim_events", "window_changed BOOLEAN DEFAULT false"),
    ("run_integrity", "corrupt INTEGER DEFAULT 0"),
    ("host_commands", "direct_refs TEXT"),  # NULL: not recorded (amendment 2)
)


class StoreMigrationError(ValueError):
    """An older store cannot be migrated as it is; it was left unchanged."""


def migrate_integrity_tables(db: duckdb.DuckDBPyConnection) -> None:
    """Key the host record tables and add newer columns, where an older store lacks them.

    Runs before any table is created, so a refused store is left exactly as it was.
    """
    existing = {
        str(row[0]) for row in db.execute("SELECT table_name FROM duckdb_tables()").fetchall()
    }
    unkeyed = [t for t in KEYED_TABLES if t in existing and not _has_primary_key(db, t)]
    for table in unkeyed:  # every table is checked before any is changed
        _refuse_unkeyable(db, table)
    db.execute("BEGIN TRANSACTION")
    try:
        _migrate(db, unkeyed, existing)
        db.execute("COMMIT")
    except duckdb.Error as exc:
        db.execute("ROLLBACK")
        msg = f"migrating the install-event tables failed, so the store was not changed: {exc}"
        raise StoreMigrationError(msg) from exc


def _migrate(db: duckdb.DuckDBPyConnection, unkeyed: list[str], existing: set[str]) -> None:
    """Every change, inside the caller's one transaction."""
    for table in unkeyed:
        _rekey(db, table)
    for table, column in _ADDED_COLUMNS:  # keyed already, but older than the column
        if table in existing:
            db.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column}")


def _has_primary_key(db: duckdb.DuckDBPyConnection, table: str) -> bool:
    row = db.execute(
        "SELECT count(*) FROM duckdb_constraints() WHERE table_name = ? "
        "AND constraint_type = 'PRIMARY KEY'",
        [table],
    ).fetchone()
    return row is not None and int(str(row[0])) > 0


def _refuse_unkeyable(db: duckdb.DuckDBPyConnection, table: str) -> None:
    """Refuse a table whose rows cannot take the (run_id, seq) key: a NULL or a repeat."""
    unnumbered = db.execute(
        f"SELECT run_id, seq FROM {table} WHERE run_id IS NULL OR seq IS NULL "  # noqa: S608 - fixed names
        "ORDER BY run_id, seq LIMIT 1"
    ).fetchone()
    if unnumbered is not None:
        run_id, seq = unnumbered
        lacking = "run id" if run_id is None else "number"
        msg = (
            f"cannot migrate {table}: a row has no {lacking} (run {run_id}, number {seq}), so "
            "its (run_id, seq) key cannot be added. The store was not changed; remove the row "
            "or re-run the affected run, then open it again"
        )
        raise StoreMigrationError(msg)
    _refuse_duplicates(db, table)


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
    """Copy ``table`` into a new table with the (run_id, seq) primary key.

    Runs inside the caller's transaction, which covers every table.
    """
    columns = ", ".join(_V1_COLUMNS[table])
    old = f"{table}_unkeyed"
    db.execute(f"ALTER TABLE {table} RENAME TO {old}")
    db.execute(KEYED_TABLES[table])
    db.execute(f"INSERT INTO {table} ({columns}) SELECT {columns} FROM {old}")  # noqa: S608 - fixed names
    db.execute(f"DROP TABLE {old}")
