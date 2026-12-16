from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from slopbench.domain.experiment import (
    Language,
    ModeId,
    ModelRef,
    NicheLevel,
    RegistryWorld,
    RunKey,
    Sampling,
    Task,
)
from slopbench.domain.observations import (
    AgentRun,
    InstallAttempt,
    InstallOutcome,
    Mention,
    RunStatus,
)
from slopguard.domain.errors import DomainError
from slopguard.domain.names import PYPI, PackageName
from slopguard.domain.package import PackageRef, Source

MODEL = ModelRef("qwen2.5-coder:7b", "sha256:" + "a" * 64)
T0 = datetime(2026, 1, 1, tzinfo=UTC)


def key(**overrides: object) -> RunKey:
    base: dict[str, object] = {
        "model": MODEL,
        "task_id": "py-001",
        "mode": ModeId("agent"),
        "world": RegistryWorld.REAL,
        "sampling": Sampling(0.0, 7),
        "rerun": 0,
    }
    base.update(overrides)
    return RunKey(**base)  # type: ignore[arg-type]


def test_run_id_is_deterministic_and_sensitive_to_every_field() -> None:
    ids = {
        key().run_id,
        key(rerun=1).run_id,
        key(world=RegistryWorld.SQUATTED).run_id,
        key(sampling=Sampling(0.7, 7)).run_id,
        key(mode=ModeId("chat")).run_id,
        key(task_id="py-002").run_id,
    }
    assert len(ids) == 6
    assert key().run_id == key().run_id
    assert len(key().run_id) == 32


@given(st.integers(min_value=0, max_value=50), st.integers(min_value=0, max_value=2**31 - 1))
def test_run_ids_never_collide_across_reruns_and_seeds(rerun: int, seed: int) -> None:
    other = key(rerun=rerun + 1, sampling=Sampling(0.0, seed))
    assert key(rerun=rerun, sampling=Sampling(0.0, seed)).run_id != other.run_id


@pytest.mark.parametrize(
    "build",
    [
        lambda: ModelRef("Bad Tag", "a" * 64),
        lambda: ModelRef("m:1", "nothex"),
        lambda: Sampling(3.0, 1),
        lambda: Sampling(0.5, -1),
        lambda: ModeId("Agent Mode"),
        lambda: key(rerun=-1),
        lambda: Task("t-1", Language.PYTHON, "web", NicheLevel.NICHE, "short", PYPI, "x"),
        lambda: Task("t-1", Language.PYTHON, "web", NicheLevel.NICHE, "x" * 30, PYPI, ""),
    ],
)
def test_invariants_reject_bad_values(build: object) -> None:
    with pytest.raises(DomainError):
        build()  # type: ignore[operator]


def test_observation_records_sanitise_text() -> None:
    ref = PackageRef(PackageName(PYPI, "demo"), None, Source.MANIFEST)
    mention = Mention("r1", ref, "requirements.txt\x1b[2J")
    assert mention.location == "requirements.txt"
    assert mention.source is Source.MANIFEST
    attempt = InstallAttempt("r1", 2, "pip\n", (ref,), InstallOutcome.SUCCEEDED, 0, is_retry=False)
    assert attempt.tool == "pip"
    with pytest.raises(DomainError):
        InstallAttempt("r1", -1, "pip", (), InstallOutcome.REFUSED, 1, is_retry=False)


def test_agent_run_duration_and_ordering() -> None:
    run = AgentRun("r1", RunStatus.COMPLETED, 3, T0, T0 + timedelta(seconds=5), "h")
    assert run.duration_seconds == 5
    with pytest.raises(DomainError):
        AgentRun("r1", RunStatus.FAILED, 1, T0, T0 - timedelta(seconds=1), "h")
