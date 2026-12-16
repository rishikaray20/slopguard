"""Test helpers shared across slopbench tests."""

import json
from datetime import UTC, datetime
from pathlib import Path

from slopbench.adapters.config.campaign_config import CampaignConfig, load_campaign_config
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
