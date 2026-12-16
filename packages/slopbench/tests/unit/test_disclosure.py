import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import respx
from sb_support import ECOSYSTEMS, JS, NOW, PY

from slopbench.adapters.disclosure.drafts import draft_dir_name, write_draft
from slopbench.application.dataset import (
    MANIFEST,
    check_digest,
    expected_files,
    leaks,
    manifest,
)
from slopbench.application.disclosure import (
    CONTACT_PLACEHOLDER,
    DRAFT_BANNER,
    find_candidates,
    flagged,
    osv_draft,
    purl,
    registry_report,
    reporter_for,
)
from slopbench.application.measurement import build_views
from slopbench.bootstrap.dataset import download_dataset, save_files
from slopbench.bootstrap.fake_world import build_fake_world
from slopbench.domain.disclosure import Candidate, Category
from slopbench.ports.results import StoredMention, StoredRun
from slopguard.adapters.config.policy_yaml import load_policy
from slopguard.adapters.memory.fakes import FixedClock
from slopguard.bootstrap.guard import build_guard
from slopguard.domain.verdict import HallucinationVerdict as V

LATE, BAD = PY.name("zz-fake-pdf-utils"), JS.name("zzfake-audiokit")


def candidate(name: object = LATE, category: Category = Category.SUSPECTED_SLOPSQUAT) -> Candidate:
    return Candidate(
        name, category, ("m:1b",), 4, 2, datetime(2025, 3, 2, tzinfo=UTC), ("1.0.0",),  # type: ignore[arg-type]
        ("MAL-1",) if category is Category.KNOWN_MALICIOUS else (), ("4 downloads/week",),
    )  # fmt: skip


def only_affected(draft: Mapping[str, object]) -> dict[str, object]:
    entries = draft["affected"]
    assert isinstance(entries, list)
    assert len(entries) == 1
    (entry,) = entries
    assert isinstance(entry, dict)
    return entry


def test_malicious_wins_over_squat_across_models() -> None:
    verdicts = {
        ("a", LATE): V.REGISTERED_AFTER_MODEL_RELEASE,
        ("b", LATE): V.KNOWN_MALICIOUS,
        ("a", PY.name("requests")): V.EXISTS,
        ("a", PY.name("made-up")): V.NOT_FOUND,  # unregistered: nothing to report to anyone
    }
    assert flagged(verdicts) == {LATE: Category.KNOWN_MALICIOUS}


def _two_runs_mentioning_late_and_bad() -> tuple[list[StoredRun], list[StoredMention]]:
    runs = [
        StoredRun(f"r{i}", "m:1b", f"t{i}", "agent", "real", 0.0, 1, 0, "completed", 2)
        for i in range(2)
    ]
    mentions = [
        StoredMention(r.run_id, n, "registry", "manifest") for r in runs for n in (LATE, BAD)
    ]
    return runs, mentions


async def test_candidates_come_with_mentions_history_and_risk_reasons() -> None:
    world = build_fake_world(ECOSYSTEMS)
    from slopbench.bootstrap.sources import FactSources, guard_sources  # noqa: PLC0415

    sources = FactSources(
        world.registry, world.registry, world.feed, world.popularity, world.registry
    )
    guard = build_guard(
        guard_sources(sources, ECOSYSTEMS),
        load_policy(None, ECOSYSTEMS),
        ECOSYSTEMS,
        FixedClock(NOW),
    )
    runs, mentions = _two_runs_mentioning_late_and_bad()
    verdicts = {("m:1b", LATE): V.REGISTERED_AFTER_MODEL_RELEASE, ("m:1b", BAD): V.KNOWN_MALICIOUS}
    views = build_views(runs, mentions, [], verdicts)
    found = await find_candidates(views, verdicts, world.registry, world.feed, guard)
    by_name = {c.name: c for c in found}
    assert by_name[LATE].category is Category.SUSPECTED_SLOPSQUAT
    assert by_name[LATE].needs_new_report
    assert (by_name[LATE].runs, by_name[LATE].tasks) == (2, 2)
    assert by_name[BAD].advisories
    assert not by_name[BAD].needs_new_report


def test_osv_draft_follows_the_contributing_rules() -> None:
    draft = osv_draft(candidate(), reporter_for(None), NOW)
    assert "id" not in draft
    assert "summary" not in draft
    affected = only_affected(draft)
    assert affected["package"] == {"ecosystem": "PyPI", "name": LATE.value, "purl": purl(LATE)}
    assert affected["versions"] == ["1.0.0"]
    assert str(draft["details"]).startswith(DRAFT_BANNER)
    assert "NOT downloaded" in str(draft["details"])
    assert draft["credits"] == [{"name": CONTACT_PLACEHOLDER, "type": "FINDER"}]


def test_unknown_versions_mean_all_versions() -> None:
    bare = Candidate(LATE, Category.SUSPECTED_SLOPSQUAT, (), 1, 1, None, (), (), ())
    draft = osv_draft(bare, "me", NOW)
    assert only_affected(draft)["ranges"] == [{"type": "SEMVER", "events": [{"introduced": "0"}]}]


def test_scoped_npm_names_are_encoded() -> None:
    scoped = JS.name("@zz/fake-kit")
    assert purl(scoped) == "pkg:npm/%40zz/fake-kit"
    report = registry_report(candidate(scoped), "me@example.invalid")
    assert "https://www.npmjs.com/package/@zz/fake-kit" in report
    assert "Report malware" in report
    assert draft_dir_name("npm", scoped.value) == "npm-_zz__fake-kit"


def test_pypi_report_points_at_the_project_form_not_the_security_inbox() -> None:
    report = registry_report(candidate(), "me@example.invalid")
    assert "Report project as malware" in report
    assert "https://pypi.org/project/zz-fake-pdf-utils/" in report
    assert report.startswith(f"# {DRAFT_BANNER}")


def test_drafts_only_go_to_ignored_places(tmp_path: Path) -> None:
    draft = osv_draft(candidate(), "me", NOW)
    with pytest.raises(ValueError, match="drafts"):
        write_draft(tmp_path / "public", "x", draft, "r")
    folder = write_draft(tmp_path / "disclosures" / "drafts", "../../x", draft, "r")
    assert folder.parent == tmp_path / "disclosures" / "drafts"
    assert json.loads((folder / "osv-draft.json").read_text("utf-8"))["affected"]
    assert write_draft(tmp_path / "withheld" / "c" / "dry", "y", draft, "r").exists()


def test_leak_scan_matches_whole_names_only() -> None:
    texts = {"report.md": "zz-fake-pdf-utils-extra and ZZ-FAKE-PDF-UTILS.", "m.json": "{}"}
    found = leaks(texts, [LATE, PY.name("pdf")])
    assert [(f.file, f.name) for f in found] == [("report.md", LATE.value)]


def test_manifest_validation() -> None:
    files = {"metrics.json": b"{}", "report.md": b"# r"}
    expected = expected_files(manifest(files, "c"))
    check_digest("metrics.json", b"{}", expected)
    with pytest.raises(ValueError, match="does not match"):
        check_digest("metrics.json", b"{ }", expected)
    bad_manifests: list[object] = [
        {},
        {"files": {"../evil.sh": {"sha256": "0" * 64}}},
        {"files": {"report.md": {}}},
    ]
    for bad in bad_manifests:
        with pytest.raises(ValueError, match="MANIFEST"):
            expected_files(bad)


@respx.mock
async def test_download_checks_every_file(tmp_path: Path) -> None:
    files = {"metrics.json": b'{"schema_version": 1}', "report.md": b"# r\n"}
    base = "https://data.example.invalid/bundle/"
    respx.get(base + MANIFEST).respond(200, json=manifest(files, "c"))
    for name, body in files.items():
        respx.get(base + name).respond(200, content=body)
    fetched = await download_dataset(base, "tests@example.invalid")
    assert fetched == files
    assert [p.name for p in save_files(tmp_path, fetched)] == ["metrics.json", "report.md"]
    respx.get(base + "report.md").mock(return_value=httpx.Response(200, content=b"tampered"))
    with pytest.raises(ValueError, match="does not match"):
        await download_dataset(base, "tests@example.invalid")
    with pytest.raises(ValueError, match="https"):
        await download_dataset("http://data.example.invalid/", "x")


def test_live_drafts_end_in_a_hard_stop_notice(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from slopbench.bootstrap import disclosure  # noqa: PLC0415
    from slopbench.interfaces import cli  # noqa: PLC0415

    async def live(_config: object) -> disclosure.DisclosureReport:
        return disclosure.DisclosureReport(
            synthetic=False,
            directory="disclosures/drafts",
            counts={"suspected-slopsquat": 2},
            drafts=2,
            new_reports=1,
        )

    monkeypatch.setattr(disclosure, "run_disclosure", live)
    monkeypatch.setattr(
        "slopbench.adapters.config.campaign_config.load_campaign_config", lambda p: p
    )
    assert cli.main(["disclose", "--config", "c.yaml"]) == 0
    err = capsys.readouterr().err
    assert "2 disclosure draft(s)" in err
    assert "HARD STOP" in err
    assert "nothing has been sent" in err


def test_dataset_fetch_needs_a_contact(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from slopbench.interfaces import cli  # noqa: PLC0415

    monkeypatch.delenv("SLOPGUARD_CONTACT", raising=False)
    argv = ["dataset-fetch", "--base-url", "https://data.example.invalid/", "--dest", "x"]
    assert cli.main(argv) == 2
    assert "SLOPGUARD_CONTACT" in capsys.readouterr().err


def test_private_locations_are_anchored_at_the_repository_root(tmp_path: Path) -> None:
    from slopbench.adapters.privacy import DRAFTS, WITHHELD, is_private_location  # noqa: PLC0415

    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    assert is_private_location(repo / "withheld" / "fake" / "x.jsonl", WITHHELD)
    assert is_private_location(repo / "disclosures" / "drafts" / "a", DRAFTS)
    assert not is_private_location(repo / "docs" / "withheld" / "x.jsonl", WITHHELD)
    assert not is_private_location(repo / "drafts" / "disclosures", DRAFTS)
    assert not is_private_location(repo / "disclosures" / "x" / "drafts", DRAFTS)
    outside = tmp_path / "scratch"
    assert is_private_location(outside / "withheld" / "x.jsonl", WITHHELD)
    assert not is_private_location(outside / "disclosures" / "public" / "drafts", DRAFTS)
    with pytest.raises(ValueError, match="docs"):
        write_draft(repo / "docs" / "withheld", "x", {}, "r")
