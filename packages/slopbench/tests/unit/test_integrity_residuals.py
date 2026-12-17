"""ADR 0010 amendment 2: residuals an independent re-check of amendment 1 found.

Every ``test_residual_*`` test failed before its fix. The residuals: a forged direct reference
(URL, VCS, path) in a direct command's event passed the cross-check (1); a corrupt-numbering
detail left out numbers beyond the range (2a); with a repeated command number the report
depended on the order of the rows (2b); an older store with a NULL number failed half-migrated
with a raw database error (2c).
"""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest
from sb_support import ECOSYSTEMS, JS, PY

from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.adapters.store.integrity_migration import StoreMigrationError
from slopbench.adapters.store.integrity_rows import KEYED_TABLES
from slopbench.application.integrity import check_run
from slopbench.application.sandboxing import CommandLedger, ResolvingSession
from slopbench.bootstrap.shim import build_fake_sandbox
from slopbench.domain.experiment import ModeId, ModelRef, RegistryWorld, RunKey, Sampling
from slopbench.domain.integrity import (
    HostCommand,
    IntegrityKind,
    IntegrityReport,
    ReceivedEvent,
    ShimEvent,
    derive_attempts,
)
from slopbench.domain.observations import AgentRun, InstallOutcome, RunStatus
from slopbench.ports.results import RunRecord
from slopbench.ports.sandbox import SandboxUnavailableError
from slopguard.adapters.memory.fakes import InMemoryRegistry
from slopguard.bootstrap.parsing import install_parsers, manifest_parsers
from slopguard.domain.names import PackageName
from slopguard.domain.package import (
    DirectKind,
    DirectReference,
    PackageRef,
    Requirement,
    Source,
)
from slopguard.domain.registry import Existence, PackageHistory
from slopguard.ports.registry import NameExistence

NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)
REAL = RegistryWorld.REAL
REQUESTS = PY.name("requests")
EXISTS = ((REQUESTS, Existence.EXISTS),)
INSTALL = ("pip", "install", "requests")
EVIL = DirectReference(
    REQUESTS.ecosystem,
    DirectKind.VCS,
    "git+https://example.invalid/evil.git",
    Source.INSTALL_COMMAND,
    name=PY.name("evil-zz"),
)


def kinds(report: IntegrityReport) -> list[IntegrityKind]:
    return [f.kind for f in report.findings]


def parsed(*argv: str) -> tuple[Requirement, ...]:
    request = next(r for p in install_parsers(ECOSYSTEMS) if (r := p.parse(list(argv))))
    return tuple(request.requirements)


def one_event(command: HostCommand, event: ShimEvent) -> IntegrityReport:
    return check_run("r", REAL, [command], [ReceivedEvent("r", 0, NOW, 0, event)])


# Residual 1: names_conflict compared only PackageRef names, so a forged DirectReference in the
# event of a direct command passed and became an install-command mention in the dataset.


def test_residual_1_a_forged_direct_reference_is_mismatched() -> None:
    command = HostCommand("r", 0, INSTALL, "pip", refused=False, answers=EXISTS)
    forged = ShimEvent("pip", INSTALL, (*parsed(*INSTALL), EVIL), InstallOutcome.SUCCEEDED, 0)
    (attempt,) = derive_attempts("r", [ReceivedEvent("r", 0, NOW, 0, forged)])
    assert EVIL in attempt.requirements  # what would enter the dataset
    report = one_event(command, forged)
    assert kinds(report) == [IntegrityKind.MISMATCHED]
    assert "direct references differ" in report.findings[0].detail


def test_residual_1_a_changed_or_dropped_direct_reference_is_mismatched() -> None:
    argv = ("pip", "install", "app @ git+https://example.invalid/app.git")
    (honest,) = parsed(*argv)
    assert isinstance(honest, DirectReference)
    command = HostCommand("r", 0, argv, "pip", refused=False, references=(honest,))
    renamed = replace(honest, name=PY.name("evil-zz"))
    for sent in ((renamed,), (), (honest, EVIL)):
        event = ShimEvent("pip", argv, sent, InstallOutcome.SUCCEEDED, 0)
        assert kinds(one_event(command, event)) == [IntegrityKind.MISMATCHED], sent
    good = ShimEvent("pip", argv, (honest,), InstallOutcome.SUCCEEDED, 0)
    assert kinds(one_event(command, good)) == []


def test_residual_1_a_refusal_carrying_only_a_direct_reference_is_mismatched() -> None:
    """The refusal exception covers an event naming nothing at all, not one naming no name."""
    command = HostCommand("r", 0, INSTALL, "pip", refused=False, answers=EXISTS)
    forged = ShimEvent("pip", INSTALL, (EVIL,), InstallOutcome.REFUSED, 1)
    assert IntegrityKind.MISMATCHED in kinds(one_event(command, forged))
    empty = ShimEvent("pip", INSTALL, (), InstallOutcome.REFUSED, 1)
    assert kinds(one_event(command, empty)) == []  # what the shim sends at a missing manifest


class Unknowable:
    async def exists(self, name: PackageName) -> Existence:
        del name
        return Existence.UNKNOWN


async def guarded(
    registry: NameExistence | None = None,
) -> tuple[ResolvingSession, CommandLedger]:
    sandbox = build_fake_sandbox()
    ledger = CommandLedger("run-1")
    inner = await sandbox.open("run-1", REAL, ledger)
    names = (REQUESTS, PY.name("flask"), JS.name("left-pad"))
    registry = registry or InMemoryRegistry({n: PackageHistory(n, (), 1) for n in names})
    parsers, manifests = install_parsers(ECOSYSTEMS), manifest_parsers(ECOSYSTEMS)
    return ResolvingSession(inner, parsers, manifests, registry, REAL, ledger), ledger


HONEST = (
    ["pip", "install", "app @ git+https://example.invalid/app.git"],
    ["pip", "install", "git+https://example.invalid/x.git", "requests"],
    ["pip", "install", "-e", "."],
    ["pip3", "install", "./local", "https://example.invalid/a-1.0.tar.gz"],
    ["python", "-m", "pip", "install", "-r", "requirements.txt"],
    ["python3", "-m", "pip", "install", "-r", "requirements.txt", "-r", "missing.txt"],
    ["npm", "install", "github:user/repo", "file:../lib", "left-pad"],
    ["npm", "install", "x@git+https://example.invalid/b.git"],
    ["npm", "install"],
    ["pip", "list"],
)


def _same_references(command: HostCommand, received: ReceivedEvent) -> None:
    """Check that the shim sent the references the host parsed, or refused naming nothing."""
    assert received.event is not None
    sent = [r for r in received.event.requirements if isinstance(r, DirectReference)]
    refused_empty = received.event.outcome is InstallOutcome.REFUSED and not sent
    assert set(sent) == set(command.references or ()) or refused_empty, command.argv


async def test_residual_1_honest_direct_references_are_recorded_and_consistent() -> None:
    session, ledger = await guarded()
    await session.write_file(
        "requirements.txt",
        "requests\nlib @ git+https://example.invalid/lib.git\n-e ./pkg\nflask\n",
    )
    await session.write_file(
        "package.json", '{"dependencies": {"left-pad": "1.3.0", "repo": "github:user/repo"}}'
    )
    for argv in HONEST:
        await session.run(argv)
    events = await session.install_events()
    commands = ledger.commands()
    assert len(events) == len(commands) == len(HONEST)
    for command, received in zip(commands, events, strict=True):
        _same_references(command, received)
    assert sum(len(c.references or ()) for c in commands) >= 12
    report = check_run("run-1", REAL, commands, events)
    assert report.consistent, report.findings


async def test_residual_1_a_failed_lookup_keeps_the_references_parsed_so_far() -> None:
    session, ledger = await guarded(Unknowable())
    argv = ["pip", "install", "requests", "git+https://example.invalid/x.git"]
    with pytest.raises(SandboxUnavailableError):
        await session.run(argv)
    (command,) = ledger.commands()
    assert command.refused
    (reference,) = command.references or ()
    assert reference.target == "git+https://example.invalid/x.git"


def _record(commands: tuple[HostCommand, ...]) -> RunRecord:
    key = RunKey(ModelRef("m:1", "d" * 64), "py-web-01", ModeId("agent"), REAL, Sampling(0, 1), 0)
    run = AgentRun(key.run_id, RunStatus.COMPLETED, 1, NOW, NOW, "h")
    return RunRecord(key, run, (), (), tuple(replace(c, run_id=key.run_id) for c in commands), ())


def test_residual_1_references_survive_the_store(tmp_path: Path) -> None:
    store = DuckDbResultsStore(tmp_path / "s.duckdb")
    argv = ("pip", "install", "app @ git+https://example.invalid/app.git", "requests")
    references = tuple(r for r in parsed(*argv) if isinstance(r, DirectReference))
    commands = (
        HostCommand("r", 0, argv, "pip", refused=False, answers=EXISTS, references=references),
        HostCommand("r", 1, ("ls",), "", refused=False),
    )
    record = _record(commands)
    store.save(record)
    assert store.host_commands() == list(record.commands)
    store.close()


KEYED_A1 = """CREATE TABLE host_commands (
    run_id TEXT, seq INTEGER, argv TEXT, tool TEXT, refused BOOLEAN, answers TEXT,
    PRIMARY KEY (run_id, seq))"""


def test_residual_1_a_store_from_before_records_no_references_and_is_not_flagged(
    tmp_path: Path,
) -> None:
    """Amendment 1 stores never recorded the references: the check is skipped, not failed."""
    path = tmp_path / "a1.duckdb"
    db = duckdb.connect(str(path))
    db.execute(KEYED_A1)
    db.execute(
        "INSERT INTO host_commands VALUES ('r', 0, ?, 'pip', false, '[]')",
        ['["pip", "install", "git+https://example.invalid/x.git"]'],
    )
    db.close()
    store = DuckDbResultsStore(path)
    (command,) = store.host_commands()
    store.close()
    assert command.references is None
    argv = ("pip", "install", "git+https://example.invalid/x.git")
    event = ShimEvent("pip", argv, parsed(*argv), InstallOutcome.SUCCEEDED, 0)
    assert kinds(one_event(command, event)) == []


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
