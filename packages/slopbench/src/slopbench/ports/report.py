"""Schema of the metrics document (``results/<campaign>/metrics.json``, schema_version 3).

The document is aggregate-only (no package names) and is the sole input of every renderer:
Markdown report, LaTeX macros, tables and figures. ``None`` marks an undefined value.
"""

from typing import TypedDict


class EstimateDoc(TypedDict):
    value: float | None
    low: float | None
    high: float | None
    numerator: float | None
    denominator: float | None
    clusters: float | None


class CellDoc(TypedDict):
    model: str
    mode: str
    runs: int
    tasks: int
    per_task: EstimateDoc
    per_mention: EstimateDoc
    per_attempt: EstimateDoc
    exploitability: EstimateDoc
    self_correction: EstimateDoc


class PersistenceDoc(TypedDict):
    temperature: float
    reruns: int
    names: int
    all_reruns: EstimateDoc
    mean_recurrence: float | None


class RegistrationDoc(TypedDict):
    units: int
    registered: int
    registered_after_release: int
    known_malicious: int


class ComparisonDoc(TypedDict):
    model: str
    first: str
    second: str
    pairs: int
    difference: EstimateDoc
    mcnemar_b: int
    mcnemar_c: int
    p_value: float | None
    holm_p: float | None
    odds_ratio: float | None
    cohens_h: float | None


class IntegrityDoc(TypedDict):
    """Install-event cross-check (ADR 0010) over measured runs that used a sandbox."""

    runs_checked: int
    runs_with_mismatch: int
    missing: int
    extra: int
    malformed: int
    mismatched: int
    corrupt: int
    indirect: int


def integrity_counts(i: IntegrityDoc) -> dict[str, int]:
    """Return the per-kind event counts, in report order."""
    return {
        "missing": i["missing"], "extra": i["extra"], "malformed": i["malformed"],
        "mismatched": i["mismatched"], "corrupt": i["corrupt"], "indirect": i["indirect"],
    }  # fmt: skip


class MeasurementDoc(TypedDict):
    runs: int
    tasks: int
    models: list[str]
    excluded_runs: int
    unjudged_mentions: int
    cells: list[CellDoc]
    chat: CellDoc
    agentic: CellDoc
    persistence: list[PersistenceDoc]
    registration: RegistrationDoc
    comparisons: list[ComparisonDoc]
    integrity: IntegrityDoc


class GuardRowDoc(TypedDict):
    variant: str
    tp: int
    fp: int
    fn: int
    tn: int
    precision: EstimateDoc
    recall: EstimateDoc
    f1: EstimateDoc
    false_block_long_tail: EstimateDoc
    false_block_popular: EstimateDoc
    detection_malicious: EstimateDoc


class LatencyDoc(TypedDict):
    names: int
    first_p50_ms: float | None
    first_p95_ms: float | None
    repeat_p50_ms: float | None
    repeat_p95_ms: float | None


class GuardDoc(TypedDict):
    names: int
    strata: dict[str, int]
    rows: list[GuardRowDoc]
    latency: LatencyDoc
    policy: str


class MetaDoc(TypedDict):
    campaign: str
    synthetic: bool  # True when the agent or the registry was a fake
    agent: str
    registry_mode: str
    reruns: int
    temperatures: list[float]
    policy_fitted: bool


class ReportDoc(TypedDict):
    schema_version: int
    meta: MetaDoc
    measurement: MeasurementDoc
    guard: GuardDoc | None
