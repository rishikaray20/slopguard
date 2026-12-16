from collections.abc import Mapping, Sequence
from itertools import count

import pytest
from sb_support import PY

from slopbench.application.guard_metrics import (
    ExistenceOnly,
    evaluate,
    held_out,
    latency,
    score_variant,
)
from slopbench.domain.labels import LabelledName, Split, Stratum
from slopguard.domain.names import PackageName
from slopguard.domain.registry import Existence
from slopguard.domain.risk import Decision


def item(name: str, stratum: Stratum, group: str = "g", split: Split = Split.TEST) -> LabelledName:
    return LabelledName(PY.name(name), stratum, split, group)


ITEMS = [
    item("popular", Stratum.POPULAR, "g1"),
    item("tail", Stratum.LONG_TAIL, "g1"),
    item("made-up", Stratum.HALLUCINATED, "g2"),
    item("made-up-two", Stratum.HALLUCINATED, "g3"),
    item("evil", Stratum.MALICIOUS, "g3"),
    item("dev-only", Stratum.HALLUCINATED, "g4", Split.DEV),
]


def test_confusion_counts_and_stratum_rates() -> None:
    blocked = {"tail", "made-up", "evil"}
    outcomes = [(i, i.name.value in blocked) for i in held_out(ITEMS)]
    row = score_variant("v", outcomes)
    assert (row.tp, row.fp, row.fn, row.tn) == (2, 1, 1, 1)
    assert row.precision.value == pytest.approx(2 / 3)
    assert row.recall.value == pytest.approx(2 / 3)
    assert row.f1.value == pytest.approx(2 / 3)
    assert row.false_block_long_tail.value == 1.0
    assert row.false_block_popular.value == 0.0
    assert row.detection_malicious.value == 1.0


class Registry:
    async def exists(self, name: PackageName) -> Existence:
        return {
            "made-up": Existence.NOT_FOUND,
            "made-up-two": Existence.UNKNOWN,
        }.get(name.value, Existence.EXISTS)


async def test_existence_only_baseline() -> None:
    detector = ExistenceOnly(Registry())
    decided = await detector.decisions([PY.name("made-up"), PY.name("made-up-two"), PY.name("x")])
    assert list(decided.values()) == [Decision.BLOCK, Decision.WARN, Decision.ALLOW]
    row = await evaluate("existence-only", detector, held_out(ITEMS))
    assert (row.tp, row.fn) == (1, 2)  # warn is not a block; malicious names exist


class Counting:
    def __init__(self) -> None:
        self.calls = 0

    async def decisions(self, names: Sequence[PackageName]) -> Mapping[PackageName, Decision]:
        self.calls += 1
        return dict.fromkeys(names, Decision.ALLOW)


async def test_latency_times_each_name_twice() -> None:
    ticks = count()
    detector = Counting()
    names = [i.name for i in ITEMS]
    timing = await latency(detector, names, timer=lambda: next(ticks) / 1000)
    assert detector.calls == 2 * len(names)
    assert timing.first_p50_ms == pytest.approx(1.0)
    assert timing.repeat_p95_ms == pytest.approx(1.0)
    empty = await latency(detector, [])
    assert empty.names == 0
