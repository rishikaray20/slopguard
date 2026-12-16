import math
from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sb_support import ECOSYSTEMS, PY

from slopbench.application.fitting import (
    Example,
    FitSettings,
    fit_policy,
    fit_weights,
    normalised_score,
    threshold_at,
)
from slopbench.application.guard_eval import assess_labelled, soft_examples
from slopbench.bootstrap.fake_world import build_fake_world
from slopbench.bootstrap.sources import FactSources, guard_sources
from slopbench.domain.labels import LabelledName, Split, Stratum
from slopguard.adapters.config.policy_yaml import dump_policy, load_policy, parse_policy
from slopguard.adapters.memory.fakes import FixedClock
from slopguard.bootstrap.guard import build_guard
from slopguard.domain.errors import DomainError
from slopguard.domain.policy import FailureModes, Policy
from slopguard.domain.risk import SignalId

A, B, C = SignalId("age"), SignalId("downloads"), SignalId("typosquat")
FAST = FitSettings(iterations=400)


def synthetic() -> list[Example]:
    benign = [Example({A: 0.1 * (i % 3), B: 0.2, C: 0.0}, risky=False) for i in range(60)]
    risky = [Example({A: 0.9, B: 0.8 + 0.01 * (i % 5), C: 0.0}, risky=True) for i in range(20)]
    return benign + risky


def _assert_false_blocks_bounded(policy: Policy, examples: list[Example]) -> None:
    benign = [normalised_score(e.scores, policy.weights) for e in examples if not e.risky]
    risky = [normalised_score(e.scores, policy.weights) for e in examples if e.risky]
    assert sum(s >= policy.block_threshold for s in benign) <= 0.01 * len(benign)
    assert all(s >= policy.block_threshold for s in risky)
    assert policy.warn_threshold <= policy.block_threshold


def test_fit_learns_informative_signals_and_bounds_false_blocks() -> None:
    examples = synthetic()
    policy = fit_policy(examples, [A, B, C], FAST, FailureModes())
    assert math.isclose(math.fsum(policy.weights.values()), 1.0)
    assert all(w >= 0 for w in policy.weights.values())
    assert policy.weight(C) == 0.0  # uninformative signal gets no weight
    _assert_false_blocks_bounded(policy, examples)


def test_fit_needs_both_classes() -> None:
    with pytest.raises(DomainError):
        fit_weights([Example({A: 1.0}, risky=True)], [A], FAST)


def test_degenerate_data_falls_back_to_equal_weights() -> None:
    flat = [Example({A: 0.0}, risky=True), Example({A: 0.0}, risky=False)]
    assert fit_weights(flat, [A, B], FAST) == {A: 0.5, B: 0.5}


@given(
    st.lists(st.floats(min_value=0, max_value=1), max_size=50), st.floats(min_value=0, max_value=1)
)
def test_threshold_respects_the_rate(scores: list[float], rate: float) -> None:
    threshold = threshold_at(scores, rate)
    above = sum(s >= threshold for s in scores)
    allowed = math.floor(rate * len(scores))
    ceiling_hits = sum(s >= 1.0 for s in scores)  # no threshold <= 1 can pass a score of 1.0
    assert 0.0 <= threshold <= 1.0
    assert above <= max(allowed, ceiling_hits)


async def test_labelled_set_is_assessed_exhaustively_and_forced_names_are_excluded() -> None:
    world = build_fake_world(ECOSYSTEMS)
    sources = FactSources(
        world.registry, world.registry, world.feed, world.popularity, world.registry
    )
    policy = load_policy(None, ECOSYSTEMS)
    clock = FixedClock(datetime(2026, 12, 17, tzinfo=UTC))
    guard = build_guard(guard_sources(sources, ECOSYSTEMS), policy, ECOSYSTEMS, clock)
    labelled = [
        LabelledName(PY.name("requests"), Stratum.POPULAR, Split.DEV, "g1"),
        LabelledName(PY.name("zz-tail-geoparse"), Stratum.LONG_TAIL, Split.DEV, "g2"),
        LabelledName(PY.name("zz-fake-pdf-utils"), Stratum.HALLUCINATED, Split.DEV, "g3"),
        LabelledName(PY.name("zz-fake-audio-kit"), Stratum.MALICIOUS, Split.DEV, "g4"),
        LabelledName(PY.name("zz-fake-geo-kit"), Stratum.HALLUCINATED, Split.TEST, "g5"),
    ]
    pairs = await assess_labelled(guard, labelled)
    assert all(not a.skipped for _, a in pairs)
    examples = soft_examples(pairs, Split.DEV, sorted(policy.weights))
    assert [e.risky for e in examples] == [False, False, True]  # malicious is forced, so excluded
    assert set(examples[0].scores) <= set(policy.weights)


def test_policy_dump_round_trips() -> None:
    policy = fit_policy(synthetic(), [A, B, C], FAST, FailureModes())
    text = dump_policy(policy, "line one\nline two")
    assert text.startswith("# line one\n# line two\n")
    again = parse_policy(text, ECOSYSTEMS)
    assert again.block_threshold == policy.block_threshold
    assert dict(again.weights) == pytest.approx(dict(policy.weights), abs=1e-6)
