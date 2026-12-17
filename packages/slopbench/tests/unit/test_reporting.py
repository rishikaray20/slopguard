"""Renderers: golden outputs from a fixed document, escaping, and the no-names rule.

Regenerate goldens with SLOPBENCH_UPDATE_GOLDEN=1.
"""

import json
import os
import re
from pathlib import Path

import pytest

from slopbench.adapters.reporting.files import read_document, write_document, write_texts
from slopbench.adapters.reporting.formatting import coordinate, latex_text, p_value, percent
from slopbench.adapters.reporting.headline import END, START, render_headline, replace_headline
from slopbench.adapters.reporting.latex import render_figures, render_macros, render_tables
from slopbench.adapters.reporting.markdown import render_markdown
from slopbench.ports.report import EstimateDoc, ReportDoc

GOLDEN = Path(__file__).resolve().parents[1] / "golden" / "report"
UPDATE = os.environ.get("SLOPBENCH_UPDATE_GOLDEN") == "1"


def est(value: float | None, low: float | None = None, high: float | None = None) -> EstimateDoc:
    low = value if low is None else low
    high = value if high is None else high
    return EstimateDoc(
        value=value, low=low, high=high, numerator=1.0, denominator=2.0, clusters=2.0
    )


def cell(model: str, mode: str) -> dict[str, object]:
    return {
        "model": model, "mode": mode, "runs": 10, "tasks": 5, "per_task": est(0.4, 0.2, 0.6),
        "per_mention": est(0.2, 0.1, 0.3), "per_attempt": est(None),
        "exploitability": est(0.3, 0.1, 0.5), "self_correction": est(0.9, 0.8, 1.0),
    }  # fmt: skip


META = {
    "campaign": "golden", "synthetic": True, "agent": "fake", "registry_mode": "fake",
    "reruns": 3, "temperatures": [0.0, 0.7], "policy_fitted": False,
}  # fmt: skip


INTEGRITY_KEYS = (
    "runs_checked", "runs_with_mismatch", "missing", "extra", "malformed", "mismatched", "corrupt",
    "indirect",
)  # fmt: skip


def document() -> ReportDoc:
    raw: object = {
        "schema_version": 3,
        "meta": META,
        "measurement": {
            "runs": 20, "tasks": 5, "models": ["m_1%:7b"], "excluded_runs": 1,
            "unjudged_mentions": 2,
            "cells": [cell("m_1%:7b", "agent"), cell("m_1%:7b", "chat")],
            "chat": cell("all", "chat"), "agentic": cell("all", "agent-modes"),
            "persistence": [{"temperature": 0.7, "reruns": 3, "names": 4,
                             "all_reruns": est(0.5, 0.25, 0.75), "mean_recurrence": 0.6}],
            "registration": {"units": 4, "registered": 1, "registered_after_release": 1,
                             "known_malicious": 0},
            "comparisons": [{"model": "m_1%:7b", "first": "agent", "second": "chat", "pairs": 10,
                             "difference": est(0.1, -0.1, 0.3), "mcnemar_b": 3, "mcnemar_c": 1,
                             "p_value": 0.625, "holm_p": 0.625, "odds_ratio": 2.33,
                             "cohens_h": 0.2}],
            "integrity": dict(zip(INTEGRITY_KEYS, (12, 2, 1, 3, 0, 1, 1, 4), strict=True)),
        },
        "guard": {
            "names": 4, "strata": {"hallucinated": 2, "popular-real": 2},
            "rows": [{"variant": "without-release_history", "tp": 2, "fp": 0, "fn": 0, "tn": 2,
                      "precision": est(1.0), "recall": est(1.0), "f1": est(1.0),
                      "false_block_long_tail": est(None), "false_block_popular": est(0.0),
                      "detection_malicious": est(None)}],
            "latency": {"names": 4, "first_p50_ms": 1.0, "first_p95_ms": 2.0,
                        "repeat_p50_ms": 0.5, "repeat_p95_ms": 0.75},
            "policy": "priors",
        },
    }  # fmt: skip
    assert isinstance(raw, dict)
    return raw  # type: ignore[return-value]


def outputs() -> dict[str, str]:
    doc = document()
    return {
        "report.md": render_markdown(doc), "macros.tex": render_macros(doc),
        "headline.md": render_headline(doc) + "\n",
        **render_tables(doc), **render_figures(doc),
    }  # fmt: skip


@pytest.mark.parametrize("name", sorted(outputs()))
def test_rendered_output_matches_golden(name: str) -> None:
    actual = outputs()[name]
    path = GOLDEN / name
    if UPDATE:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(actual, encoding="utf-8", newline="\n")
    assert actual == path.read_text(encoding="utf-8")


def test_untrusted_text_is_escaped_for_latex() -> None:
    assert latex_text("m_1%:7b") == r"m\_1\%:7b"
    assert latex_text("a\x1b[31m{b}") == r"a\{b\}"  # the whole ANSI sequence goes
    assert coordinate("m_1%:7b agent") == "m-1--7b-agent"
    macros = render_macros(document())
    assert r"\@namedef{sg@cell.m-1--7b.agent.per_mention}{20.0\%}" in macros
    assert "%:" not in macros.split("\n", 1)[1]  # no raw percent after the header comment


def test_formatting_helpers() -> None:
    assert percent(None, latex=True) == "n/a"
    assert percent(0.1234, latex=False) == "12.3%"
    assert p_value(0.0001) == "<0.001"
    assert p_value(None) == "n/a"


def test_document_round_trip_and_schema_check(tmp_path: Path) -> None:
    path = write_document(tmp_path / "m.json", document())
    assert read_document(path) == document()
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"schema_version": 99}), encoding="utf-8")
    with pytest.raises(ValueError, match="schema_version"):
        read_document(bad)


def test_texts_are_written_by_base_name_only(tmp_path: Path) -> None:
    (written,) = write_texts(tmp_path, {"../escape.tex": "x"})
    assert written == tmp_path / "escape.tex"


def test_headline_names_the_main_guard_and_replaces_only_the_marked_block() -> None:
    doc = document()
    assert doc["guard"] is not None
    doc["guard"]["rows"][0]["variant"] = "slopguard"
    block = render_headline(doc)
    assert "slopguard caught 100.0%" in block
    assert "SYNTHETIC" in block
    readme = f"# t\n\n{START}\nold\n{END}\n\nrest\n"
    assert replace_headline(readme, block) == f"# t\n\n{block}\n\nrest\n"
    for broken in ("no markers", f"{END}\n{START}", f"{START}{END}{START}{END}"):
        with pytest.raises(ValueError, match="marker"):
            replace_headline(broken, block)


def test_every_value_the_paper_reads_is_generated() -> None:
    r"""The paper (\sgval{key}) and blog draft ([[key]]) only use values the report produces."""
    doc = document()
    measurement, guard = doc["measurement"], doc["guard"]
    assert guard is not None
    (warm,) = measurement["persistence"]
    measurement["persistence"] = [{**warm, "temperature": 0.0}, warm]
    (row,) = guard["rows"]
    guard["rows"] = [{**row, "variant": "slopguard"}, {**row, "variant": "existence-only"}]
    source = (Path(__file__).resolve().parents[4] / "paper" / "main.tex").read_text("utf-8")
    paper = re.sub(r"(?<!\\)%.*", "", source)  # drop comments
    used = set(re.findall(r"\\sgval\{([^}]+)\}", paper))
    blog = (Path(__file__).resolve().parents[4] / "docs" / "blog" / "draft.md").read_text("utf-8")
    blog = re.sub(r"<!--.*?-->", "", blog, flags=re.DOTALL)
    used |= set(re.findall(r"\[\[([^\]]+)\]\]", blog))
    defined = set(re.findall(r"\\@namedef\{sg@([^}]+)\}", render_macros(doc)))
    assert used
    assert used - defined == set()


def test_markdown_cells_cannot_break_the_table() -> None:
    doc = document()
    assert doc["guard"] is not None
    doc["guard"]["rows"][0]["variant"] = "evil | extra | cells"
    doc["guard"]["policy"] = "p\x1b[31m\nforged"
    text = render_markdown(doc)
    assert "evil \\| extra \\| cells" in text
    assert "\x1b" not in text
    assert "policy: p[31mforged" not in text
    assert "policy: pforged" in text
