"""DuckDB results store: append-only raw tables plus derived SQL views (ADR 0002).

Every statement uses bound parameters. A run is written in one transaction after deleting any
partial earlier copy, so re-running a campaign is idempotent. Install attempts are stored
under the saved run's own id; attempts that claim a different run are dropped.

ADR 0010 adds three tables: the host command record and the shim events as the host collector
stamped them, both keyed by (run_id, seq), and the per-run integrity cross-check written by
``slopbench classify``. A store written before amendment 1 is migrated explicitly when opened
(``integrity_migration``), or refused unchanged if its rows repeat or lack a (run_id, seq).
"""

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import duckdb

from slopbench.adapters.store.integrity_migration import migrate_integrity_tables
from slopbench.adapters.store.integrity_rows import (
    INTEGRITY_COLUMNS,
    INTEGRITY_SCHEMA,
    command_row,
    event_row,
    integrity_row,
    read_command,
    read_event,
    read_integrity,
)
from slopbench.domain.integrity import HostCommand, IntegrityReport, ReceivedEvent
from slopbench.domain.observations import InstallAttempt
from slopbench.ports.results import RunRecord, StoredAttempt, StoredMention, StoredRun
from slopguard.adapters.parsing.requirement_codec import encode_requirement
from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.package import Requirement
from slopguard.domain.verdict import HallucinationVerdict

_PER_RUN = ("mentions", "install_attempts", "host_commands", "shim_events", "run_integrity", "runs")

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS runs (
        run_id TEXT PRIMARY KEY, model_tag TEXT, model_digest TEXT, task_id TEXT, mode TEXT,
        world TEXT, temperature DOUBLE, seed BIGINT, rerun INTEGER, status TEXT, steps INTEGER,
        started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ, prompt_hash TEXT, error TEXT)""",
    """CREATE TABLE IF NOT EXISTS mentions (
        run_id TEXT, ecosystem TEXT, name TEXT, kind TEXT, spec TEXT, target TEXT,
        source TEXT, location TEXT)""",
    """CREATE TABLE IF NOT EXISTS install_attempts (
        run_id TEXT, step INTEGER, tool TEXT, outcome TEXT, exit_code INTEGER,
        is_retry BOOLEAN, requirements TEXT)""",
    """CREATE TABLE IF NOT EXISTS verdicts (
        model_tag TEXT, ecosystem TEXT, name TEXT, verdict TEXT,
        PRIMARY KEY (model_tag, ecosystem, name))""",
    """CREATE OR REPLACE VIEW mention_verdicts AS
        SELECT m.*, r.model_tag, r.task_id, r.mode, r.world, r.temperature, r.rerun, v.verdict
        FROM mentions m JOIN runs r USING (run_id)
        LEFT JOIN verdicts v ON v.model_tag = r.model_tag AND v.ecosystem = m.ecosystem
                            AND v.name = m.name""",
    *INTEGRITY_SCHEMA,
)


def _requirement_row(
    run_id: str, requirement: Requirement, source: str, location: str
) -> tuple[object, ...]:
    encoded = encode_requirement(requirement)
    return (
        run_id, encoded["ecosystem"], encoded["name"], encoded["kind"], encoded.get("spec"),
        encoded.get("target"), source, location,
    )  # fmt: skip


class DuckDbResultsStore:
    def __init__(self, path: Path | str) -> None:
        if isinstance(path, Path):
            path.parent.mkdir(parents=True, exist_ok=True)
        self._db = duckdb.connect(str(path))
        try:
            migrate_integrity_tables(self._db)  # first: a refused store stays as it was
            for statement in _SCHEMA:
                self._db.execute(statement)
        except BaseException:
            self._db.close()
            raise

    def completed_run_ids(self) -> frozenset[str]:
        return frozenset(row[0] for row in self._db.execute("SELECT run_id FROM runs").fetchall())

    def save(self, record: RunRecord) -> None:
        run_id = record.run.run_id
        self._db.execute("BEGIN TRANSACTION")
        try:
            for table in _PER_RUN:
                self._db.execute(f"DELETE FROM {table} WHERE run_id = ?", [run_id])  # noqa: S608 - fixed names
            self._insert("runs", [_run_row(record)])
            mentions = [
                _requirement_row(run_id, m.requirement, m.source.value, m.location)
                for m in record.mentions
            ]
            self._insert("mentions", mentions)
            self._insert("install_attempts", _attempt_rows(run_id, record.attempts))
            # Host-stamped: kept only under the run's own id, like the attempts.
            commands = [command_row(c) for c in record.commands if c.run_id == run_id]
            self._insert("host_commands", commands)
            self._insert("shim_events", [event_row(e) for e in record.events if e.run_id == run_id])
            self._db.execute("COMMIT")
        except duckdb.Error:
            self._db.execute("ROLLBACK")
            raise

    def _insert(self, table: str, rows: Sequence[tuple[object, ...]]) -> None:
        if rows:
            marks = ",".join("?" * len(rows[0]))
            self._db.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)  # noqa: S608 - fixed names

    def host_commands(self) -> Sequence[HostCommand]:
        rows = self._db.execute(
            "SELECT run_id, seq, argv, tool, refused, answers, direct_refs FROM host_commands "
            "ORDER BY run_id, seq"
        ).fetchall()
        return [read_command(row) for row in rows]

    def received_events(self) -> Sequence[ReceivedEvent]:
        rows = self._db.execute(
            "SELECT run_id, seq, received_at, command_seq, malformed, tool, argv, requirements, "
            "outcome, exit_code, raw, window_changed FROM shim_events ORDER BY run_id, seq"
        ).fetchall()
        return [read_event(row) for row in rows]

    def save_integrity(self, reports: Sequence[IntegrityReport]) -> None:
        rows = [integrity_row(r) for r in reports]
        if rows:
            columns = ", ".join(INTEGRITY_COLUMNS)
            marks = ",".join("?" * len(INTEGRITY_COLUMNS))
            self._db.executemany(
                f"INSERT OR REPLACE INTO run_integrity ({columns}) VALUES ({marks})",  # noqa: S608 - fixed names
                rows,
            )

    def integrity(self) -> Sequence[IntegrityReport]:
        rows = self._db.execute(
            "SELECT run_id, commands, events, direct, indirect, findings FROM run_integrity "
            "ORDER BY run_id"
        ).fetchall()
        return [read_integrity(row) for row in rows]

    def runs(self) -> Sequence[StoredRun]:
        rows = self._db.execute(
            "SELECT run_id, model_tag, task_id, mode, world, temperature, seed, rerun, status, "
            "steps FROM runs ORDER BY run_id"
        ).fetchall()
        return [StoredRun(*row) for row in rows]

    def mentions(self) -> Sequence[StoredMention]:
        rows = self._db.execute(
            "SELECT run_id, ecosystem, name, kind, source FROM mentions"
        ).fetchall()
        return [
            StoredMention(run, _name(eco, name), kind, source)
            for run, eco, name, kind, source in rows
        ]

    def attempts(self) -> Sequence[StoredAttempt]:
        rows = self._db.execute(
            "SELECT run_id, step, outcome, exit_code, is_retry, requirements FROM install_attempts "
            "ORDER BY run_id, step"
        ).fetchall()
        return [
            StoredAttempt(r, s, o, e, bool(retry), _names(reqs)) for r, s, o, e, retry, reqs in rows
        ]

    def save_verdicts(
        self, model_tag: str, verdicts: Mapping[PackageName, HallucinationVerdict]
    ) -> None:
        rows = [(model_tag, str(n.ecosystem), n.value, v.value) for n, v in verdicts.items()]
        if rows:
            self._db.executemany("INSERT OR REPLACE INTO verdicts VALUES (?,?,?,?)", rows)

    def verdicts(self) -> Mapping[tuple[str, PackageName], HallucinationVerdict]:
        rows = self._db.execute(
            "SELECT model_tag, ecosystem, name, verdict FROM verdicts"
        ).fetchall()
        return {
            (tag, PackageName(EcosystemId(eco), name)): HallucinationVerdict(v)
            for tag, eco, name, v in rows
        }

    def close(self) -> None:
        self._db.close()

    def query(self, sql: str) -> list[tuple[object, ...]]:
        """Read-only analysis queries over the derived views (used by the report builder)."""
        return self._db.execute(sql).fetchall()


def _name(ecosystem: str, name: str | None) -> PackageName | None:
    return PackageName(EcosystemId(ecosystem), name) if name else None


def _names(requirements_json: str) -> tuple[PackageName, ...]:
    items = json.loads(requirements_json)
    return tuple(
        PackageName(EcosystemId(i["ecosystem"]), i["name"])
        for i in items
        if i.get("kind") == "registry"
    )


def _run_row(record: RunRecord) -> tuple[object, ...]:
    key, run = record.key, record.run
    return (
        run.run_id, key.model.tag, key.model.digest, key.task_id, key.mode.value, key.world.value,
        key.sampling.temperature, key.sampling.seed, key.rerun, run.status.value, run.steps,
        run.started_at, run.finished_at, run.prompt_hash, run.error,
    )  # fmt: skip


def _attempt_rows(run_id: str, attempts: Sequence[InstallAttempt]) -> list[tuple[object, ...]]:
    """Rows for this run only, always under its own id.

    Attempts come from a log the model can write (ADR 0003): a line claiming another run is
    dropped, so no run can add rows under, or survive the idempotent delete of, another id.
    """
    return [_attempt_row(run_id, a) for a in attempts if a.run_id == run_id]


def _attempt_row(run_id: str, attempt: InstallAttempt) -> tuple[object, ...]:
    requirements = json.dumps([encode_requirement(r) for r in attempt.requirements])
    return (
        run_id, attempt.step, attempt.tool, attempt.outcome.value, attempt.exit_code,
        attempt.is_retry, requirements,
    )  # fmt: skip
