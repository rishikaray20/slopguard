"""Test helpers shared across slopbench tests."""

from datetime import UTC, datetime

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
