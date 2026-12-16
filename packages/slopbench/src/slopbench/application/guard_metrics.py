"""Guard evaluation on the TEST split: baselines, ablations, metrics, latency (docs/metrics.md).

A detector answers "allow, warn or block" for each name. The guard itself (and every ablation)
is wrapped as one; the naive existence-only check is a separate, deliberately simple detector.
A positive prediction is BLOCK; labels come from the stratum (hallucinated and malicious are
risky). Bootstrap clusters are the label groups (the task that first produced the name).
"""

import statistics
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Protocol

from slopbench.application.statistics import Estimate, ratio_estimate
from slopbench.domain.labels import LabelledName, Split, Stratum
from slopguard.domain.names import PackageName
from slopguard.domain.package import PackageRef, Source
from slopguard.domain.registry import Existence
from slopguard.domain.risk import Decision
from slopguard.ports.guard import Mode, PackageAssessor
from slopguard.ports.registry import NameExistence

_EXISTENCE_DECISION: Mapping[Existence, Decision] = MappingProxyType({
    Existence.NOT_FOUND: Decision.BLOCK,
    Existence.UNKNOWN: Decision.WARN,
    Existence.EXISTS: Decision.ALLOW,
})  # fmt: skip


class Detector(Protocol):
    async def decisions(self, names: Sequence[PackageName]) -> Mapping[PackageName, Decision]: ...


class AssessorDetector:
    """The guard (or an ablation of it) in runtime mode, as the CLI would run it."""

    def __init__(self, assessor: PackageAssessor) -> None:
        self._assessor = assessor

    async def decisions(self, names: Sequence[PackageName]) -> Mapping[PackageName, Decision]:
        refs = [PackageRef(n, None, Source.MANIFEST) for n in names]
        return {a.ref.name: a.decision for a in await self._assessor.assess(refs, Mode.RUNTIME)}


class ExistenceOnly:
    """Baseline: block names the registry does not have, warn when it cannot be asked."""

    def __init__(self, existence: NameExistence) -> None:
        self._existence = existence

    async def decisions(self, names: Sequence[PackageName]) -> Mapping[PackageName, Decision]:
        return {n: _EXISTENCE_DECISION[await self._existence.exists(n)] for n in names}


@dataclass(frozen=True, slots=True)
class GuardRow:
    variant: str
    tp: int
    fp: int
    fn: int
    tn: int
    precision: Estimate
    recall: Estimate
    f1: Estimate
    false_block_long_tail: Estimate  # stratum (b)
    false_block_popular: Estimate  # stratum (a)
    detection_malicious: Estimate  # stratum (d)


def _grouped(
    items: Iterable[tuple[LabelledName, bool]],
    part: Callable[[LabelledName, bool], tuple[int, int]],
) -> list[tuple[float, float]]:
    sums: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for item, blocked in items:
        num, den = part(item, blocked)
        sums[item.group][0] += num
        sums[item.group][1] += den
    return [(a, b) for a, b in sums.values() if b]


def _stratum_rate(stratum: Stratum) -> Callable[[LabelledName, bool], tuple[int, int]]:
    def part(item: LabelledName, blocked: bool) -> tuple[int, int]:  # noqa: FBT001
        return (int(blocked), 1) if item.stratum is stratum else (0, 0)

    return part


def _counts(item: LabelledName, blocked: bool) -> tuple[int, int, int]:  # noqa: FBT001
    """Return the (true positive, false positive, false negative) indicators of one outcome."""
    return (
        int(blocked and item.risky),
        int(blocked and not item.risky),
        int(not blocked and item.risky),
    )


def _confusion(outcomes: Sequence[tuple[LabelledName, bool]]) -> tuple[int, int, int, int]:
    """Return (tp, fp, fn, tn) over all outcomes."""
    tp = fp = fn = 0
    for item, blocked in outcomes:
        t, f, n = _counts(item, blocked)
        tp, fp, fn = tp + t, fp + f, fn + n
    return tp, fp, fn, len(outcomes) - tp - fp - fn


def score_variant(variant: str, outcomes: Sequence[tuple[LabelledName, bool]]) -> GuardRow:
    """Metrics for one detector, from (label, blocked) pairs."""
    tp, fp, fn, tn = _confusion(outcomes)

    def ratio(f: Callable[[int, int, int], tuple[int, int]]) -> Estimate:
        return ratio_estimate(_grouped(outcomes, lambda i, b: f(*_counts(i, b))))

    return GuardRow(
        variant, tp, fp, fn, tn,
        ratio(lambda t, f, _: (t, t + f)),
        ratio(lambda t, _, n: (t, t + n)),
        ratio(lambda t, f, n: (2 * t, 2 * t + f + n)),
        ratio_estimate(_grouped(outcomes, _stratum_rate(Stratum.LONG_TAIL))),
        ratio_estimate(_grouped(outcomes, _stratum_rate(Stratum.POPULAR))),
        ratio_estimate(_grouped(outcomes, _stratum_rate(Stratum.MALICIOUS))),
    )  # fmt: skip


def held_out(labelled: Iterable[LabelledName]) -> list[LabelledName]:
    return [item for item in labelled if item.split is Split.TEST]


async def evaluate(variant: str, detector: Detector, test: Sequence[LabelledName]) -> GuardRow:
    decided = await detector.decisions([item.name for item in test])
    outcomes = [(item, decided[item.name] is Decision.BLOCK) for item in test]
    return score_variant(variant, outcomes)


@dataclass(frozen=True, slots=True)
class Latency:
    names: int
    first_p50_ms: float  # first assessment by a freshly built guard
    first_p95_ms: float
    repeat_p50_ms: float  # the same names again (memo and caches warm)
    repeat_p95_ms: float


def _p95(values: Sequence[float]) -> float:
    if len(values) < 2:  # noqa: PLR2004 - quantiles need two points
        return values[0] if values else float("nan")
    return statistics.quantiles(values, n=20, method="inclusive")[-1]


async def latency(
    detector: Detector,
    names: Sequence[PackageName],
    timer: Callable[[], float] = time.perf_counter,
) -> Latency:
    passes: list[list[float]] = [[], []]
    for timings in passes:
        for name in names:
            start = timer()
            await detector.decisions([name])
            timings.append((timer() - start) * 1000)
    first, repeat = passes
    median = statistics.median if names else (lambda _: float("nan"))
    return Latency(len(names), median(first), _p95(first), median(repeat), _p95(repeat))
