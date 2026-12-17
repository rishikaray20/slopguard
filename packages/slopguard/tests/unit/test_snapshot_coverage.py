"""npm snapshot coverage (ADR 0004): estimated denominator, stored metadata and report output."""

import hashlib
import json
import sqlite3
from pathlib import Path

import pytest
import respx
from sg_support import NOW, VERIFIED

from slopguard.adapters.http.fetcher import HttpFetcher
from slopguard.adapters.output.json_report import render_json
from slopguard.adapters.output.sarif import render_sarif
from slopguard.adapters.output.text import render_text
from slopguard.adapters.snapshot.npm_total import REPLICATE_DB_URL, fetch_npm_total
from slopguard.adapters.snapshot.store import SqliteNameSnapshot
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.errors import DomainError
from slopguard.domain.names import NPM, PYPI, EcosystemId
from slopguard.domain.registry import RegistrySnapshot, RegistryTotal, SnapshotCompleteness
from slopguard.ports.registry import SourceUnavailableError
from slopguard.ports.report import CheckReport

JS = NpmEcosystem()
PY_NAME = PyPIEcosystem().name("idna")
SEEDS = [JS.name("react"), JS.name("left-pad"), JS.name("@types/node"), JS.name("react")]
TOTAL = RegistryTotal(4_738_442, "npm replicate /registry/ doc_count (update_seq 153279239)")


def _replicate_body() -> str:
    """Return the recorded ``GET /registry/`` reply body (headers above the blank line dropped)."""
    text = (VERIFIED / "npm-listing" / "replicate_registry_db.txt").read_text(encoding="utf-8")
    return text.split("\n\n")[-1].strip()


def _npm_store() -> SqliteNameSnapshot:
    store = SqliteNameSnapshot(sqlite3.connect(":memory:"))
    store.replace(
        RegistrySnapshot(NPM, NOW, "npm popularity seeds", len(SEEDS), total=TOTAL), SEEDS
    )
    return store


def test_registry_total_validation_and_sanitising() -> None:
    assert RegistryTotal(3, "doc\x1b[2J count").basis == "doc count"
    for count, basis in ((0, "x"), (-1, "x"), (5, ""), (5, "\x07")):
        with pytest.raises(DomainError):
            RegistryTotal(count, basis)
    assert RegistrySnapshot(NPM, NOW, "seeds", 3).coverage_share is None


@respx.mock
async def test_npm_total_from_the_recorded_replicate_reply(fetcher: HttpFetcher) -> None:
    respx.get(REPLICATE_DB_URL).respond(200, text=_replicate_body())
    total = await fetch_npm_total(fetcher)
    assert total.count == 4_738_442
    assert "update_seq 153279239" in total.basis
    assert "/registry/" in total.basis


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (403, "{}"),  # Cloudflare block (npm-listing.md section 6)
        (404, "{}"),
        (200, "{}"),
        (200, "not json"),
        (200, '{"doc_count": "many", "update_seq": 1}'),
        (200, '{"doc_count": 0, "update_seq": "opaque"}'),
    ],
)
@respx.mock
async def test_npm_total_refuses_unusable_replies(
    fetcher: HttpFetcher, status: int, body: str
) -> None:
    respx.get(REPLICATE_DB_URL).respond(status, text=body)
    with pytest.raises(SourceUnavailableError):
        await fetch_npm_total(fetcher)


def test_partial_npm_snapshot_records_estimated_coverage() -> None:
    store = _npm_store()
    meta = store.metadata(NPM)
    assert meta is not None
    assert meta.name_count == 3  # duplicates removed before counting
    assert meta.completeness is SnapshotCompleteness.PARTIAL
    assert meta.total == TOTAL
    assert meta.coverage_share == pytest.approx(3 / 4_738_442)
    assert [s.ecosystem for s in store.snapshots()] == [NPM]


def _manifest(store: SqliteNameSnapshot, ecosystem: EcosystemId, directory: Path) -> object:
    exported = store.export(ecosystem, directory)
    return json.loads(exported.with_suffix("").with_suffix(".json").read_text("utf-8"))


def test_exported_manifest_carries_completeness_and_coverage(tmp_path: Path) -> None:
    manifest = _manifest(_npm_store(), NPM, tmp_path)
    assert isinstance(manifest, dict)
    assert manifest["complete"] is False
    assert manifest["completeness"] == "partial"
    assert manifest["coverage"] == {
        "names": 3,
        "estimated_total": 4_738_442,
        "basis": TOTAL.basis,
        "share": 3 / 4_738_442,
        "label": "estimated",
    }
    store = SqliteNameSnapshot(sqlite3.connect(":memory:"))
    complete = SnapshotCompleteness.COMPLETE
    store.replace(RegistrySnapshot(PYPI, NOW, "simple", 1, completeness=complete), [PY_NAME])
    assert _manifest(store, PYPI, tmp_path / "pypi") == {
        "ecosystem": "pypi",
        "taken_at": NOW.isoformat(),
        "source": "simple",
        "count": 1,
        "complete": True,
        "completeness": "complete",
        "coverage": None,
        "sha256": hashlib.sha256(b"idna\n").hexdigest(),
    }


def test_store_upgrades_an_old_database_and_distrusts_odd_rows() -> None:
    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE TABLE snapshots (ecosystem TEXT PRIMARY KEY, taken_at TEXT NOT NULL,"
        " source TEXT NOT NULL, count INTEGER NOT NULL, complete INTEGER NOT NULL)"
    )
    rows = [("pypi", NOW.isoformat(), "old", 2, 1), ("npm", NOW.isoformat(), "old", 2, 0)]
    db.executemany("INSERT INTO snapshots VALUES (?, ?, ?, ?, ?)", rows)
    store = SqliteNameSnapshot(db)
    assert store.completeness(PYPI) is SnapshotCompleteness.COMPLETE
    assert store.completeness(NPM) is SnapshotCompleteness.PARTIAL
    db.execute("UPDATE snapshots SET completeness = 'everything', total = 9 WHERE ecosystem='npm'")
    meta = store.metadata(NPM)
    assert meta is not None
    assert meta.completeness is SnapshotCompleteness.PARTIAL  # unknown text never means complete
    assert meta.total is None  # a total without its basis is not used
    SqliteNameSnapshot(db)  # opening an upgraded database again changes nothing


def _report() -> CheckReport:
    pypi = RegistrySnapshot(
        PYPI, NOW, "pypi simple index", 969_000, completeness=SnapshotCompleteness.COMPLETE
    )
    npm = RegistrySnapshot(NPM, NOW, "npm seeds\x1b[31m", 12_000, total=TOTAL)
    return CheckReport((), snapshots=(npm, pypi))


def test_machine_reports_show_snapshot_provenance_and_estimated_coverage() -> None:
    report = _report()
    entries = json.loads(render_json(report))["snapshots"]
    assert entries[0]["completeness"] == "partial"
    assert entries[0]["source"] == "npm seeds"
    assert entries[0]["coverage"]["label"] == "estimated"
    assert entries[0]["coverage"]["estimated_total"] == 4_738_442
    assert entries[0]["coverage"]["share"] == pytest.approx(12_000 / 4_738_442, rel=1e-3)
    assert entries[1]["coverage"] is None
    sarif = json.loads(render_sarif(report, "1"))["runs"][0]["properties"]
    assert sarif["slopguardSnapshots"] == entries


def test_verbose_text_shows_snapshot_provenance_and_estimated_coverage() -> None:
    report = _report()
    text = render_text(report, verbose=True)
    assert "snapshot: npm partial, 12,000 names from npm seeds" in text
    assert "coverage 0.253% of 4,738,442 (estimated;" in text
    assert "snapshot: pypi complete, 969,000 names" in text
    assert "\x1b" not in text
    assert "snapshot:" not in render_text(report)
    tiny = RegistrySnapshot(NPM, NOW, "seeds", 2, total=TOTAL)
    assert "coverage <0.001% of" in render_text(CheckReport((), snapshots=(tiny,)), verbose=True)


def test_reports_without_snapshots_keep_their_shape() -> None:
    report = CheckReport(())
    assert json.loads(render_json(report))["snapshots"] == []
    assert "properties" not in json.loads(render_sarif(report, "1"))["runs"][0]
