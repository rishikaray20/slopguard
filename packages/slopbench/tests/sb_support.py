"""Test helpers shared across slopbench tests."""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from slopbench.adapters.config.campaign_config import CampaignConfig, load_campaign_config
from slopbench.adapters.fakes.sandbox import FakeState
from slopbench.domain.integrity import ReceivedEvent, derive_attempts
from slopbench.domain.observations import InstallAttempt
from slopbench.ports.sandbox import CommandWindow
from slopguard.domain.ecosystem import (
    EcosystemRegistry,
    NpmEcosystem,
    PyPIEcosystem,
    builtin_ecosystems,
)

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
PY = PyPIEcosystem()
JS = NpmEcosystem()
ECOSYSTEMS = EcosystemRegistry(builtin_ecosystems())

REPO = Path(__file__).resolve().parents[3]
VERIFIED = REPO / "docs" / "verification" / "fixtures"


def load_fixture(relative: str) -> object:
    return json.loads((VERIFIED / relative).read_text(encoding="utf-8"))


FAKE = REPO / "config" / "fake.yaml"


def fake_config(tmp_path: Path, **overrides: object) -> CampaignConfig:
    raw = load_campaign_config(FAKE).model_dump()
    raw.update(
        {
            "store_path": tmp_path / "r.duckdb",
            "tasks_path": REPO / "tasks" / "tasks.v1.yaml",
            "prompts_dir": REPO / "prompts",
            "task_limit": 4,
            "reruns": 2,
            "temperatures": (0.0,),
        }
    )
    raw.update(overrides)
    return CampaignConfig.model_validate(raw)


class Window:
    """A settable CommandWindow for tests."""

    def __init__(self, current: int | None = None) -> None:
        self.seq = current

    def current(self) -> int | None:
        return self.seq


def fake_attempts(state: FakeState) -> list[InstallAttempt]:
    """Install attempts as the host derives them from a fake run's received events."""
    return list(derive_attempts("fake-run", state.events()))


@dataclass
class StubCollector:
    """Implements EventCollector without a socket (the Docker adapter's tests run anywhere)."""

    received: tuple[ReceivedEvent, ...] = ()
    started: bool = False
    closed: bool = False

    async def start(self) -> None:
        self.started = True

    def events(self) -> tuple[ReceivedEvent, ...]:
        return self.received

    async def close(self) -> None:
        self.closed = True


@dataclass
class StubCollectors:
    """A CollectorFactory that keeps every collector it made."""

    made: list[StubCollector] = field(default_factory=list)

    def __call__(self, run_id: str, window: CommandWindow, directory: Path) -> StubCollector:
        del run_id, window, directory
        self.made.append(StubCollector())
        return self.made[-1]
