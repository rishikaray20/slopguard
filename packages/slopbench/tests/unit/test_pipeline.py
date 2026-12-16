"""Section 8: the fake end-to-end pipeline runs offline and publishes aggregates only."""

import json
from pathlib import Path

import pytest
from sb_support import fake_config

from slopbench.adapters.config.campaign_config import CampaignConfig
from slopbench.adapters.reporting.headline import END, START
from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.interfaces import cli
from slopguard.domain.verdict import HallucinationVerdict as V


@pytest.fixture
def config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, CampaignConfig]:
    monkeypatch.chdir(tmp_path)
    config = fake_config(
        tmp_path,
        name="e2e",
        labelled_path=tmp_path / "withheld" / "labelled" / "set.jsonl",
        withheld_dir=tmp_path / "withheld",
        results_dir=tmp_path / "results",
        paper_generated_dir=tmp_path / "paper" / "generated",
        task_limit=6,
        reruns=3,
    )
    path = tmp_path / "e2e.yaml"
    path.write_text(json.dumps(config.model_dump(mode="json")), encoding="utf-8")
    return path, config


def test_fake_pipeline_end_to_end(config_file: tuple[Path, CampaignConfig]) -> None:
    path, config = config_file
    assert cli.main(["pipeline", "--config", str(path)]) == 0
    results = config.results_dir / "e2e"
    metrics = json.loads((results / "metrics.json").read_text("utf-8"))
    assert metrics["meta"]["synthetic"] is True
    assert metrics["guard"]["rows"][0]["variant"] == "slopguard"
    generated = sorted(p.name for p in config.paper_generated_dir.iterdir())
    assert "macros.tex" in generated
    assert "table-rates.tex" in generated
    assert_aggregate_only(results, config)
    assert (config.withheld_dir / "e2e" / "persistent-unregistered.jsonl").exists()


def assert_aggregate_only(results: Path, config: CampaignConfig) -> None:
    published = [
        results / "metrics.json",
        results / "report.md",
        *config.paper_generated_dir.iterdir(),
    ]
    for artifact in published:  # aggregate only: no fake-world package name anywhere
        assert "zz" not in artifact.read_text("utf-8"), artifact


def test_report_renders_from_metrics_alone(config_file: tuple[Path, CampaignConfig]) -> None:
    path, config = config_file
    assert cli.main(["pipeline", "--config", str(path)]) == 0
    config.store_path.unlink()  # the renderer must not need raw results
    from slopbench.bootstrap.report import render_report  # noqa: PLC0415

    rendered = render_report(config)
    assert Path(rendered.markdown).read_text("utf-8").startswith("# Results: campaign `e2e`")


def test_withheld_lists_refuse_public_paths(tmp_path: Path) -> None:
    from slopbench.adapters.store.labels_jsonl import write_withheld_rows  # noqa: PLC0415

    with pytest.raises(ValueError, match="withheld"):
        write_withheld_rows(tmp_path / "results" / "names.jsonl", [{"name": "x"}])


def test_disclose_and_export_after_the_pipeline(
    config_file: tuple[Path, CampaignConfig], capsys: pytest.CaptureFixture[str]
) -> None:
    path, config = config_file
    assert cli.main(["pipeline", "--config", str(path)]) == 0
    assert_disclose_keeps_fakes_withheld(path, capsys)
    bundle_root = config.results_dir.parent / "dataset"
    assert cli.main(["dataset-export", "--config", str(path), "--dest", str(bundle_root)]) == 0
    bundle = sorted(p.name for p in (bundle_root / "e2e").iterdir())
    assert bundle == [
        "DATASET.md",
        "MANIFEST.json",
        "labelled-summary.json",
        "metrics.json",
        "report.md",
    ]
    leak_a_withheld_name_into_the_report(config)
    assert cli.main(["dataset-export", "--config", str(path), "--dest", str(bundle_root)]) == 2
    assert_headline_guarded(path, config)


def assert_disclose_keeps_fakes_withheld(path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert cli.main(["disclose", "--config", str(path)]) == 0
    summary = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert summary["synthetic"] is True
    assert "withheld" in summary["directory"]  # fake findings never reach disclosures/drafts
    assert not (Path.cwd() / "disclosures").exists()


def leak_a_withheld_name_into_the_report(config: CampaignConfig) -> None:
    report = config.results_dir / "e2e" / "report.md"
    store = DuckDbResultsStore(config.store_path)
    withheld = next(n for (_, n), v in store.verdicts().items() if v is V.NOT_FOUND)
    store.close()
    report.write_text(report.read_text("utf-8") + f"\n{withheld.value}\n", encoding="utf-8")


def assert_headline_guarded(path: Path, config: CampaignConfig) -> None:
    readme = config.results_dir.parent / "README.md"
    readme.write_text(f"# x\n{START}\npending\n{END}\n", encoding="utf-8")
    assert cli.main(["headline", "--config", str(path), "--readme", str(readme)]) == 2
    assert "pending" in readme.read_text("utf-8")  # synthetic data never reaches the README
    flags = ["--readme", str(readme), "--allow-synthetic"]
    assert cli.main(["headline", "--config", str(path), *flags]) == 0
    assert "SYNTHETIC" in readme.read_text("utf-8")
