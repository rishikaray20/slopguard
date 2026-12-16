from datetime import UTC, datetime, timedelta

import pytest

from slopguard.domain.errors import DomainError
from slopguard.domain.names import PYPI, PackageName
from slopguard.domain.policy import Policy, ScoreAccumulator
from slopguard.domain.registry import Existence, MaliciousRecord, PackageHistory, Release
from slopguard.domain.risk import Cost, Decision, RiskScore, RiskSignalResult, SignalId
from slopguard.domain.verdict import HallucinationVerdict, PackageFacts, classify

A, B = SignalId("a"), SignalId("b")
POLICY = Policy({A: 3.0, B: 1.0}, warn_threshold=0.4, block_threshold=0.7)


def result(signal: SignalId, score: float) -> RiskSignalResult:
    return RiskSignalResult(signal, score, f"{signal} scored")


def test_decision_ordering() -> None:
    assert Decision.strictest([Decision.WARN, Decision.ALLOW]) is Decision.WARN
    assert Decision.strictest([]) is Decision.ALLOW
    assert Cost.LOCAL.order < Cost.NETWORK.order


def test_signal_validation() -> None:
    with pytest.raises(DomainError):
        SignalId("Bad-Id")
    with pytest.raises(DomainError):
        result(A, 1.5)


def test_score_combines_and_orders_reasons() -> None:
    score = RiskScore.combine([result(B, 1.0), result(A, 0.5)], POLICY.weights)
    assert score.value == pytest.approx(2.5 / 4)
    assert score.reasons == ("a scored", "b scored")
    with pytest.raises(DomainError):
        RiskScore.combine([], {A: 0.0})


def test_policy_thresholds_and_ablation() -> None:
    assert POLICY.decide(0.1) is Decision.ALLOW
    assert POLICY.decide(0.5) is Decision.WARN
    assert POLICY.decide(0.7) is Decision.BLOCK
    assert POLICY.without(A).total_weight == 1.0
    for weights, warn, block in [({A: -1.0}, 0.1, 0.2), ({A: 0.0}, 0.1, 0.2), ({A: 1.0}, 0.5, 0.2)]:
        with pytest.raises(DomainError):
            Policy(weights, warn, block)


def test_accumulator_settles_early_when_outcome_is_fixed() -> None:
    acc = ScoreAccumulator(POLICY, [A, B])
    assert acc.settled() is None
    acc.add(result(A, 1.0))
    assert acc.settled() is Decision.BLOCK
    low = ScoreAccumulator(POLICY, [A, B])
    low.add(result(A, 0.0))
    assert low.settled() is Decision.ALLOW
    skipped = ScoreAccumulator(POLICY, [A, B])
    skipped.skip(A)
    assert skipped.settled() is Decision.ALLOW


NAME = PackageName(PYPI, "demo")
RELEASE = datetime(2024, 6, 1, tzinfo=UTC)


def facts(
    existence: Existence, first: datetime | None = None, *, bad: bool = False
) -> PackageFacts:
    history = PackageHistory(NAME, (Release(first, "1"),), 1) if first else None
    malicious = (MaliciousRecord("MAL-1", NAME),) if bad else ()
    return PackageFacts(existence, history, malicious)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (facts(Existence.NOT_FOUND), HallucinationVerdict.NOT_FOUND),
        (facts(Existence.UNKNOWN), HallucinationVerdict.UNDETERMINED),
        (facts(Existence.EXISTS, RELEASE - timedelta(days=9)), HallucinationVerdict.EXISTS),
        (facts(Existence.EXISTS), HallucinationVerdict.EXISTS),
        (
            facts(Existence.EXISTS, RELEASE + timedelta(days=9)),
            HallucinationVerdict.REGISTERED_AFTER_MODEL_RELEASE,
        ),
        (facts(Existence.EXISTS, bad=True), HallucinationVerdict.KNOWN_MALICIOUS),
    ],
)
def test_classify(given: PackageFacts, expected: HallucinationVerdict) -> None:
    assert classify(given, RELEASE) is expected


def test_unknown_release_date_never_claims_registered_after() -> None:
    late = facts(Existence.EXISTS, RELEASE + timedelta(days=9))
    assert classify(late, None) is HallucinationVerdict.EXISTS


def test_hallucination_flags() -> None:
    assert HallucinationVerdict.NOT_FOUND.is_hallucination
    assert not HallucinationVerdict.EXISTS.is_hallucination
