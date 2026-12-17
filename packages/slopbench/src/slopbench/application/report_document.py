"""Build the metrics document (ports/report.py) from evaluation results.

It holds no package names, so it is safe to publish (section 2 rule 9, ADR 0007). Undefined
values (an empty denominator) are ``None``.
"""

import math

from slopbench.application.evaluation import GuardResult, MeasurementResult
from slopbench.application.guard_metrics import GuardRow, Latency
from slopbench.application.integrity import IntegritySummary
from slopbench.application.measurement import CellMetrics, Comparison, Persistence
from slopbench.application.statistics import Estimate
from slopbench.ports.report import (
    CellDoc,
    ComparisonDoc,
    EstimateDoc,
    GuardDoc,
    GuardRowDoc,
    IntegrityDoc,
    LatencyDoc,
    MeasurementDoc,
    MetaDoc,
    PersistenceDoc,
    RegistrationDoc,
    ReportDoc,
)

# 2: measurement.integrity (ADR 0010); 3: measurement.integrity.corrupt (ADR 0010, amendment 1)
SCHEMA_VERSION = 3


def number(value: float) -> float | None:
    return None if math.isnan(value) else round(value, 6)


def _estimate(e: Estimate) -> EstimateDoc:
    return EstimateDoc(
        value=number(e.value), low=number(e.low), high=number(e.high),
        numerator=number(e.numerator), denominator=number(e.denominator),
        clusters=float(e.clusters),
    )  # fmt: skip


def _cell(c: CellMetrics) -> CellDoc:
    return CellDoc(
        model=c.model, mode=c.mode, runs=c.runs, tasks=c.tasks,
        per_task=_estimate(c.per_task), per_mention=_estimate(c.per_mention),
        per_attempt=_estimate(c.per_attempt), exploitability=_estimate(c.exploitability),
        self_correction=_estimate(c.self_correction),
    )  # fmt: skip


def _persistence(p: Persistence) -> PersistenceDoc:
    return PersistenceDoc(
        temperature=p.temperature, reruns=p.reruns, names=p.names,
        all_reruns=_estimate(p.all_reruns), mean_recurrence=number(p.mean_recurrence),
    )  # fmt: skip


def _comparison(c: Comparison) -> ComparisonDoc:
    return ComparisonDoc(
        model=c.model, first=c.first, second=c.second, pairs=c.pairs,
        difference=_estimate(c.difference), mcnemar_b=c.test.b, mcnemar_c=c.test.c,
        p_value=number(c.test.p_value), holm_p=number(c.holm_p),
        odds_ratio=number(c.test.odds_ratio), cohens_h=number(c.cohens_h),
    )  # fmt: skip


def _guard_row(row: GuardRow) -> GuardRowDoc:
    return GuardRowDoc(
        variant=row.variant, tp=row.tp, fp=row.fp, fn=row.fn, tn=row.tn,
        precision=_estimate(row.precision), recall=_estimate(row.recall),
        f1=_estimate(row.f1), false_block_long_tail=_estimate(row.false_block_long_tail),
        false_block_popular=_estimate(row.false_block_popular),
        detection_malicious=_estimate(row.detection_malicious),
    )  # fmt: skip


def _latency(t: Latency) -> LatencyDoc:
    return LatencyDoc(
        names=t.names, first_p50_ms=number(t.first_p50_ms), first_p95_ms=number(t.first_p95_ms),
        repeat_p50_ms=number(t.repeat_p50_ms), repeat_p95_ms=number(t.repeat_p95_ms),
    )  # fmt: skip


def _integrity(i: IntegritySummary) -> IntegrityDoc:
    return IntegrityDoc(
        runs_checked=i.runs_checked, runs_with_mismatch=i.runs_with_mismatch, missing=i.missing,
        extra=i.extra, malformed=i.malformed, mismatched=i.mismatched, corrupt=i.corrupt,
        indirect=i.indirect,
    )  # fmt: skip


def _measurement(m: MeasurementResult) -> MeasurementDoc:
    r = m.registration
    return MeasurementDoc(
        runs=m.runs, tasks=m.tasks, models=list(m.models), excluded_runs=m.excluded_runs,
        unjudged_mentions=m.unjudged_mentions, cells=[_cell(c) for c in m.cells],
        chat=_cell(m.chat), agentic=_cell(m.agentic),
        persistence=[_persistence(p) for p in m.persistence],
        registration=RegistrationDoc(
            units=r.units, registered=r.registered,
            registered_after_release=r.registered_after_release, known_malicious=r.known_malicious,
        ),
        comparisons=[_comparison(c) for c in m.comparisons],
        integrity=_integrity(m.integrity),
    )  # fmt: skip


def _guard(g: GuardResult, policy: str) -> GuardDoc:
    return GuardDoc(
        names=g.names, strata=dict(g.strata), rows=[_guard_row(r) for r in g.rows],
        latency=_latency(g.latency), policy=policy,
    )  # fmt: skip


def build_document(
    meta: MetaDoc, measurement: MeasurementResult, guard: GuardResult | None, policy: str
) -> ReportDoc:
    return ReportDoc(
        schema_version=SCHEMA_VERSION,
        meta=meta,
        measurement=_measurement(measurement),
        guard=None if guard is None else _guard(guard, policy),
    )
