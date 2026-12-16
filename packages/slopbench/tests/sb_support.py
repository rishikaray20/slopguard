"""Test helpers shared across slopbench tests."""

import json
from datetime import UTC, datetime
from pathlib import Path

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
