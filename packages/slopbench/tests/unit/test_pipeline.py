"""Section 8: the fake end-to-end pipeline runs offline and publishes aggregates only."""

import json
from pathlib import Path

import pytest
from sb_support import fake_config

from slopbench.adapters.config.campaign_config import CampaignConfig
from slopbench.interfaces import cli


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
    published = [
        results / "metrics.json",
        results / "report.md",
        *config.paper_generated_dir.iterdir(),
    ]
    for artifact in published:  # aggregate only: no fake-world package name anywhere
        assert "zz" not in artifact.read_text("utf-8"), artifact
    assert (config.withheld_dir / "e2e" / "persistent-unregistered.jsonl").exists()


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
