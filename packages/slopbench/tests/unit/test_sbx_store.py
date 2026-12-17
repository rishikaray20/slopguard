"""The store keeps a run's rows under that run's own id only (ADR 0003, ADR 0010)."""

from pathlib import Path

from sb_support import NOW, PY

from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.domain.experiment import ModeId, ModelRef, RegistryWorld, RunKey, Sampling
from slopbench.domain.integrity import (
    HostCommand,
    IntegrityFinding,
    IntegrityKind,
    IntegrityReport,
    ReceivedEvent,
    ShimEvent,
)
from slopbench.domain.observations import AgentRun, InstallAttempt, InstallOutcome, RunStatus
from slopbench.ports.results import RunRecord
from slopguard.domain.package import PackageRef, Source
from slopguard.domain.registry import Existence


def key(rerun: int) -> RunKey:
    model = ModelRef("m:1", "d" * 64)
    return RunKey(model, "py-web-01", ModeId("agent"), RegistryWorld.REAL, Sampling(0, 1), rerun)


def record(run_key: RunKey, *claimed: str) -> RunRecord:
    attempts = tuple(
        InstallAttempt(run_id, step, "pip", (), InstallOutcome.SUCCEEDED, 0, is_retry=False)
        for step, run_id in enumerate(claimed)
    )
    run = AgentRun(run_key.run_id, RunStatus.COMPLETED, 1, NOW, NOW, "h")
    return RunRecord(run_key, run, (), attempts)


def test_attempts_claiming_another_run_are_not_stored(tmp_path: Path) -> None:
    store = DuckDbResultsStore(tmp_path / "s.duckdb")
    victim, forger = key(0), key(1)
    store.save(record(victim, victim.run_id))
    store.save(record(forger, forger.run_id, victim.run_id, "made-up"))
    rows = [(a.run_id, a.step) for a in store.attempts()]
    assert sorted(rows) == sorted([(victim.run_id, 0), (forger.run_id, 0)])
    store.save(record(victim))  # the victim's idempotent re-save leaves none of its rows
    assert [a.run_id for a in store.attempts()] == [forger.run_id]
    store.close()


def test_commands_events_and_integrity_round_trip(tmp_path: Path) -> None:
    store = DuckDbResultsStore(tmp_path / "s.duckdb")
    own, other = key(0), key(1)
    answers = ((PY.name("ghost-pkg-zz"), Existence.NOT_FOUND),)
    commands = (
        HostCommand(
            own.run_id, 0, ("pip", "install", "ghost-pkg-zz"), "pip", refused=False, answers=answers
        ),
        HostCommand(own.run_id, 1, ("curl", "x"), "", refused=True),
        HostCommand("someone-else", 0, ("ls",), "", refused=False),  # dropped
    )
    reference = PackageRef(PY.name("ghost-pkg-zz"), None, Source.INSTALL_COMMAND)
    event = ShimEvent("pip", commands[0].argv, (reference,), InstallOutcome.FAILED_NOT_FOUND, 1)
    events = (
        ReceivedEvent(own.run_id, 0, NOW, 0, event),
        ReceivedEvent(own.run_id, 1, NOW, None, None, "undecodable event"),
        ReceivedEvent("someone-else", 0, NOW, None, None, "x"),  # dropped
    )
    base = record(own)
    store.save(RunRecord(base.key, base.run, (), (), commands, events))
    assert store.host_commands() == list(commands[:2])
    assert store.received_events() == list(events[:2])
    check_integrity_rows(store, own, other)
    store.close()


def check_integrity_rows(store: DuckDbResultsStore, own: RunKey, other: RunKey) -> None:
    finding = IntegrityFinding(IntegrityKind.MALFORMED, None, 1, "undecodable event")
    report = IntegrityReport(own.run_id, 2, 2, 1, 0, (finding,))
    store.save_integrity([report])
    store.save_integrity([report])  # replaced, not duplicated
    assert store.integrity() == [report]
    counts = store.query("SELECT missing, extra, malformed, mismatched FROM run_integrity")
    assert counts == [(0, 0, 1, 0)]
    store.save(record(other))
    store.save(record(own))  # a re-saved run loses its stale record and cross-check
    assert store.host_commands() == []
    assert store.received_events() == []
    assert store.integrity() == []
