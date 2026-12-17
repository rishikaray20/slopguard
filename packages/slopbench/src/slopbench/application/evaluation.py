"""Evaluation use cases: measurement metrics from the results store, guard metrics on TEST."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from slopbench.application.guard_metrics import (
    Detector,
    GuardRow,
    Latency,
    evaluate,
    held_out,
    latency,
)
from slopbench.application.integrity import IntegritySummary, summarise
from slopbench.application.measurement import (
    CellMetrics,
    Comparison,
    Persistence,
    Registration,
    Views,
    build_views,
    cell_metrics,
    mode_comparisons,
    persistence,
    pooled,
    registration,
)
from slopbench.domain.labels import LabelledName
from slopbench.ports.results import ResultsStore


@dataclass(frozen=True, slots=True)
class MeasurementResult:
    runs: int
    tasks: int
    models: tuple[str, ...]
    excluded_runs: int
    unjudged_mentions: int
    cells: tuple[CellMetrics, ...]
    chat: CellMetrics
    agentic: CellMetrics
    persistence: tuple[Persistence, ...]
    registration: Registration
    comparisons: tuple[Comparison, ...]
    integrity: IntegritySummary


def load_views(store: ResultsStore) -> Views:
    return build_views(store.runs(), store.mentions(), store.attempts(), store.verdicts())


def measure(views: Views, store: ResultsStore) -> MeasurementResult:
    kept = {v.run.run_id for v in views.runs}  # failed runs are excluded here too
    return MeasurementResult(
        len(views.runs),
        len({v.run.task_id for v in views.runs}),
        tuple(sorted({v.run.model_tag for v in views.runs})),
        views.excluded_runs,
        views.unjudged_mentions,
        tuple(cell_metrics(views)),
        pooled(views, agentic=False),
        pooled(views, agentic=True),
        tuple(persistence(views)),
        registration(views, store.verdicts()),
        tuple(mode_comparisons(views)),
        summarise(r for r in store.integrity() if r.run_id in kept),
    )


@dataclass(frozen=True, slots=True)
class GuardResult:
    names: int
    strata: Mapping[str, int]
    rows: tuple[GuardRow, ...]
    latency: Latency


async def evaluate_guard(
    detectors: Mapping[str, Detector], fresh: Detector, labelled: Sequence[LabelledName]
) -> GuardResult:
    """Score every detector on the TEST split; time ``fresh`` (a newly built full guard)."""
    test = held_out(labelled)
    rows = [await evaluate(name, detector, test) for name, detector in detectors.items()]
    timed = await latency(fresh, [item.name for item in test])
    strata = Counter(item.stratum.value for item in test)
    return GuardResult(len(test), dict(sorted(strata.items())), tuple(rows), timed)
