"""Test helpers shared across slopguard tests (importable, unlike conftest)."""

import json
from datetime import UTC, datetime
from pathlib import Path

from slopguard.adapters.http.fetcher import HttpSettings

REPO = Path(__file__).resolve().parents[3]
VERIFIED = REPO / "docs" / "verification" / "fixtures"
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
SETTINGS = HttpSettings(user_agent="slopguard-tests/0", max_retries=2, min_interval_seconds=0)


def load_fixture(relative: str) -> object:
    return json.loads((VERIFIED / relative).read_text(encoding="utf-8"))
