import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from slopbench.application.statistics import (
    Cluster,
    cohens_h,
    difference_estimate,
    holm,
    mcnemar,
    ratio_estimate,
)


def test_ratio_is_a_ratio_of_sums_with_an_interval_around_it() -> None:
    estimate = ratio_estimate([(1, 4), (3, 4), (0, 2), (2, 2)])
    assert estimate.value == pytest.approx(6 / 12)
    assert estimate.low <= estimate.value <= estimate.high
    assert estimate.clusters == 4


def test_bootstrap_is_reproducible() -> None:
    clusters = [(i % 3, 3) for i in range(20)]
    assert ratio_estimate(clusters) == ratio_estimate(clusters)


def test_constant_data_has_a_degenerate_interval() -> None:
    estimate = ratio_estimate([(1, 1)] * 10)
    assert (estimate.value, estimate.low, estimate.high) == (1.0, 1.0, 1.0)


def test_empty_input_is_undefined_not_zero() -> None:
    estimate = ratio_estimate([])
    assert math.isnan(estimate.value)
    assert estimate.clusters == 0
    assert math.isnan(difference_estimate([]).value)


def test_paired_difference() -> None:
    clusters = [Cluster(((1, 1), (0, 1))), Cluster(((1, 1), (1, 1))), Cluster(((0, 1), (0, 1)))]
    estimate = difference_estimate(clusters)
    assert estimate.value == pytest.approx(2 / 3 - 1 / 3)
    assert estimate.low <= estimate.value <= estimate.high


def test_mcnemar_exact() -> None:
    result = mcnemar([(True, False)] * 10)
    assert (result.b, result.c) == (10, 0)
    assert result.p_value == pytest.approx(2 * 0.5**10)
    assert result.odds_ratio == pytest.approx(10.5 / 0.5)
    assert mcnemar([(True, True), (False, False)]).p_value == 1.0


def test_holm_matches_a_worked_example() -> None:
    adjusted = holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert adjusted == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})


@given(st.dictionaries(st.text(min_size=1, max_size=3), st.floats(0, 1), min_size=1, max_size=8))
def test_holm_never_lowers_a_p_value_and_stays_monotone(p_values: dict[str, float]) -> None:
    adjusted = holm(p_values)
    assert all(adjusted[k] >= p_values[k] for k in p_values)
    assert all(v <= 1.0 for v in adjusted.values())
    ordered = sorted(p_values, key=lambda k: (p_values[k], k))
    assert [adjusted[k] for k in ordered] == sorted(adjusted[k] for k in ordered)


def test_cohens_h() -> None:
    assert cohens_h(0.5, 0.5) == 0.0
    assert cohens_h(1.0, 0.0) == pytest.approx(math.pi)
    assert math.isnan(cohens_h(math.nan, 0.2))
