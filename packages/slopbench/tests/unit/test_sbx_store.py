"""The store keeps a run's install attempts under that run's own id only (ADR 0003)."""

from pathlib import Path

from sb_support import NOW

from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.domain.experiment import ModeId, ModelRef, RegistryWorld, RunKey, Sampling
from slopbench.domain.observations import AgentRun, InstallAttempt, InstallOutcome, RunStatus
from slopbench.ports.results import RunRecord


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
