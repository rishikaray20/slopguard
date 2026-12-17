"""ADR 0010 amendment 2: residuals an independent re-check of amendment 1 found.

Every ``test_residual_*`` test failed before its fix. The residuals: a corrupt-numbering detail
left out numbers beyond the range (2a); with a repeated command number the report depended on
the order of the rows (2b); an older store with a NULL number failed half-migrated with a raw
database error (2c).
"""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest
from sb_support import PY

from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.adapters.store.integrity_migration import StoreMigrationError
from slopbench.adapters.store.integrity_rows import KEYED_TABLES
from slopbench.application.integrity import check_run
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.integrity import HostCommand, IntegrityKind, ReceivedEvent, ShimEvent
from slopbench.domain.observations import InstallOutcome
from slopguard.domain.package import PackageRef, Source
from slopguard.domain.registry import Existence

NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)
REAL = RegistryWorld.REAL


def kinds(report: object) -> list[IntegrityKind]:
    return [f.kind for f in report.findings]  # type: ignore[attr-defined]


# Residual 2a: for command numbers [0, 100] the detail said only "missing [1]".


def test_residual_2a_numbers_beyond_the_range_are_listed() -> None:
    commands = [
        HostCommand("r", 0, ("ls",), "", refused=False),
        HostCommand("r", 100, ("ls",), "", refused=False),
    ]
    (finding,) = check_run("r", REAL, commands, []).findings
    assert finding.kind is IntegrityKind.CORRUPT
    assert "missing [1], repeated [], out of range [100]" in finding.detail


# Residual 2b: with a repeated command number the first row was checked, so [a, b] and [b, a]
# gave different reports.


def _repeated() -> tuple[list[HostCommand], list[ReceivedEvent]]:
    x = PackageRef(PY.name("x"), None, Source.INSTALL_COMMAND)
    pip = HostCommand(
        "r", 0, ("pip", "install", "x"), "pip", refused=False,
        answers=((PY.name("x"), Existence.EXISTS),),
    )  # fmt: skip
    ls = HostCommand("r", 0, ("ls",), "", refused=False)
    event = ShimEvent("pip", ("pip", "install", "x"), (x,), InstallOutcome.SUCCEEDED, 0)
    other = replace(event, exit_code=1, outcome=InstallOutcome.FAILED_NOT_FOUND)
    events = [ReceivedEvent("r", 0, NOW, 0, event), ReceivedEvent("r", 0, NOW, 0, other)]
    return [pip, ls], events


def test_residual_2b_repeated_numbers_give_the_same_report_in_any_order() -> None:
    commands, events = _repeated()
    forward = check_run("r", REAL, commands, events)
    backward = check_run("r", REAL, commands[::-1], events[::-1])
    assert forward == backward
    assert kinds(forward) == [IntegrityKind.CORRUPT] * 2 + [IntegrityKind.EXTRA] * 2
    assert forward.direct == 0  # neither command of the repeated number is checked
    extra = [f.detail for f in forward.findings if f.kind is IntegrityKind.EXTRA]
    assert all("recorded more than once" in d for d in extra)


# Residual 2c: an older store with a NULL number raised a raw ConstraintException and was left
# half-migrated (host_commands keyed, shim_events not).


OLD = (
    """CREATE TABLE host_commands (
        run_id TEXT, seq INTEGER, argv TEXT, tool TEXT, refused BOOLEAN, answers TEXT)""",
    """CREATE TABLE shim_events (
        run_id TEXT, seq INTEGER, received_at TEXT, command_seq INTEGER, malformed BOOLEAN,
        tool TEXT, argv TEXT, requirements TEXT, outcome TEXT, exit_code INTEGER, raw TEXT)""",
    """CREATE TABLE run_integrity (
        run_id TEXT PRIMARY KEY, commands INTEGER, events INTEGER, direct INTEGER,
        indirect INTEGER, missing INTEGER, extra INTEGER, malformed INTEGER,
        mismatched INTEGER, findings TEXT)""",
    "INSERT INTO host_commands VALUES ('r', 0, '[\"ls\"]', '', false, '[]')",
)
EVENT_ROW = (
    "INSERT INTO shim_events VALUES "
    "({run}, {seq}, '2026-12-17T12:00:00+00:00', 0, true, '', '[]', '[]', '', NULL, 'junk')"
)


def _old_store(path: Path, run: str, seq: str) -> None:
    db = duckdb.connect(str(path))
    for statement in (*OLD, EVENT_ROW.format(run=run, seq=seq)):
        db.execute(statement)
    db.close()


def _shape(path: Path) -> list[tuple[object, ...]]:
    """Every table's columns and primary keys: unchanged means the migration did nothing."""
    db = duckdb.connect(str(path))
    try:
        columns = db.execute(
            "SELECT table_name, column_name FROM duckdb_columns() ORDER BY table_name, column_index"
        ).fetchall()
        keys = db.execute(
            "SELECT table_name FROM duckdb_constraints() WHERE constraint_type = 'PRIMARY KEY' "
            "ORDER BY table_name"
        ).fetchall()
    finally:
        db.close()
    return [*columns, *keys]


@pytest.mark.parametrize(
    ("run", "seq", "missing"), [("'r'", "NULL", "number"), ("NULL", "0", "run id")]
)
def test_residual_2c_a_null_key_is_refused_before_anything_changes(
    tmp_path: Path, run: str, seq: str, missing: str
) -> None:
    path = tmp_path / "old.duckdb"
    _old_store(path, run, seq)
    before = _shape(path)
    with pytest.raises(StoreMigrationError, match=f"shim_events: a row has no {missing}"):
        DuckDbResultsStore(path)
    assert _shape(path) == before


def test_residual_2c_a_failure_midway_leaves_the_store_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "old.duckdb"
    _old_store(path, "'r'", "0")
    before = _shape(path)
    monkeypatch.setitem(KEYED_TABLES, "shim_events", "CREATE TABLE shim_events (x")
    with pytest.raises(StoreMigrationError, match="the store was not changed"):
        DuckDbResultsStore(path)
    assert _shape(path) == before  # host_commands, migrated first, was rolled back too
    monkeypatch.undo()
    store = DuckDbResultsStore(path)  # and the same store still migrates afterwards
    assert [c.seq for c in store.host_commands()] == [0]
    store.close()
