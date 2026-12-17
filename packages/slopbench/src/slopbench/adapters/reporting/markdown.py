"""Markdown report (``results/<campaign>/report.md``), rendered from the metrics document only."""

from slopbench.adapters.reporting.formatting import (
    data_note,
    p_value,
    percent,
    plain,
    with_interval,
)
from slopbench.ports.report import (
    CellDoc,
    GuardDoc,
    GuardRowDoc,
    MeasurementDoc,
    ReportDoc,
    integrity_counts,
)
from slopguard.domain.text import sanitize_line

RATE_HEADER = [
    "Model", "Mode", "Runs", "Per task", "Per mention", "Per install attempt",
    "Exploitability (squatted)", "Self-correction (real)",
]  # fmt: skip
COMPARISON_HEADER = [
    "Model", "Comparison", "Pairs", "Difference (per task)", "b/c", "p", "Holm p", "Cohen's h",
]  # fmt: skip
INTEGRITY_HEADER = [
    "Missing events", "Extra events", "Malformed events", "Mismatched events",
    "Corrupt host records", "Indirect events",
]  # fmt: skip
PERSISTENCE_HEADER = ["Temperature", "Reruns", "Names", "In every rerun", "Mean recurrence"]
GUARD_HEADER = [
    "Variant", "Precision", "Recall", "F1", "False-block long tail (b)",
    "False-block popular (a)", "Malicious detected (d)",
]  # fmt: skip


def _cell(text: str) -> str:
    """Sanitise a table cell and escape the pipe so data cannot add or shift columns."""
    return sanitize_line(text, 120).replace("|", "\\|")


def _row(cells: list[str]) -> str:
    return "| " + " | ".join(_cell(c) for c in cells) + " |"


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    return [_row(header), _row(["---"] * len(header)), *(_row(r) for r in rows), ""]


def _rate_cells(c: CellDoc) -> list[str]:
    return [
        sanitize_line(c["model"], 60), sanitize_line(c["mode"], 40), str(c["runs"]),
        with_interval(c["per_task"], latex=False), with_interval(c["per_mention"], latex=False),
        with_interval(c["per_attempt"], latex=False),
        with_interval(c["exploitability"], latex=False),
        with_interval(c["self_correction"], latex=False),
    ]  # fmt: skip


def _persistence_rows(m: MeasurementDoc) -> list[list[str]]:
    return [
        [plain(p["temperature"], 1), str(p["reruns"]), str(p["names"]),
         with_interval(p["all_reruns"], latex=False), percent(p["mean_recurrence"], latex=False)]
        for p in m["persistence"]
    ]  # fmt: skip


def _comparison_rows(m: MeasurementDoc) -> list[list[str]]:
    return [
        [sanitize_line(c["model"], 60), sanitize_line(f"{c['first']} - {c['second']}", 80),
         str(c["pairs"]), with_interval(c["difference"], latex=False),
         f"{c['mcnemar_b']}/{c['mcnemar_c']}", p_value(c["p_value"]), p_value(c["holm_p"]),
         plain(c["cohens_h"], 2)]
        for c in m["comparisons"]
    ]  # fmt: skip


def _measurement(m: MeasurementDoc) -> list[str]:
    r = m["registration"]
    rates = [_rate_cells(c) for c in [*m["cells"], m["chat"], m["agentic"]]]
    registration = (
        f"{r['registered']} of {r['units']} (model, name) units resolve today: "
        f"{r['registered_after_release']} registered after the model's release, "
        f"{r['known_malicious']} flagged malicious."
    )
    return [
        "## Hallucination rates (95% CIs, tasks resampled)", "",
        *_table(RATE_HEADER, rates),
        "## Persistence across reruns", "",
        *_table(PERSISTENCE_HEADER, _persistence_rows(m)),
        "## Mode comparisons (paired McNemar, Holm-corrected)", "",
        *_table(COMPARISON_HEADER, _comparison_rows(m)),
        "## Registration state of hallucinated names", "",
        registration, "",
        *_integrity(m),
    ]  # fmt: skip


def _integrity(m: MeasurementDoc) -> list[str]:
    i = m["integrity"]
    counts = [str(n) for n in integrity_counts(i).values()]
    summary = (
        f"{i['runs_with_mismatch']} of {i['runs_checked']} sandbox runs have at least one "
        "disagreement between the host command record and the shim events. Install attempts "
        "come from those events; runs with disagreements are kept and reported here."
    )
    return [
        "## Install-event integrity (host cross-check, ADR 0010)", "",
        summary, "",
        *_table(INTEGRITY_HEADER, [counts]),
    ]  # fmt: skip


def _guard_cells(r: GuardRowDoc) -> list[str]:
    return [
        sanitize_line(r["variant"], 60), with_interval(r["precision"], latex=False),
        with_interval(r["recall"], latex=False), with_interval(r["f1"], latex=False),
        with_interval(r["false_block_long_tail"], latex=False),
        with_interval(r["false_block_popular"], latex=False),
        with_interval(r["detection_malicious"], latex=False),
    ]  # fmt: skip


def _guard(g: GuardDoc) -> list[str]:
    t = g["latency"]
    strata = ", ".join(f"{sanitize_line(k, 40)}: {v}" for k, v in g["strata"].items())
    policy = sanitize_line(g["policy"], 60)
    title = f"## Guard on the TEST split ({g['names']} names; {strata}; policy: {policy})"
    timing = (
        f"Latency per package: first assessment p50 {plain(t['first_p50_ms'], 2)} ms, "
        f"p95 {plain(t['first_p95_ms'], 2)} ms; repeat p50 {plain(t['repeat_p50_ms'], 2)} ms, "
        f"p95 {plain(t['repeat_p95_ms'], 2)} ms. Real-adapter benchmarks: docs/performance.md."
    )
    return [title, "", *_table(GUARD_HEADER, [_guard_cells(r) for r in g["rows"]]), timing, ""]


def render_markdown(doc: ReportDoc) -> str:
    m, meta = doc["measurement"], doc["meta"]
    summary = (
        f"{m['runs']} runs over {m['tasks']} tasks and {len(m['models'])} models "
        f"({m['excluded_runs']} failed runs excluded; {m['unjudged_mentions']} mentions with an "
        "undetermined verdict left out of every denominator)."
    )
    guard = _guard(doc["guard"]) if doc["guard"] else ["## Guard", "", "Not evaluated.", ""]
    title = f"# Results: campaign `{sanitize_line(meta['campaign'], 60)}`"
    return "\n".join([title, "", f"> {data_note(doc)}", "", summary, "", *_measurement(m), *guard])
