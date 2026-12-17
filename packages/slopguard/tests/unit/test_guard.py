from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path

import pytest
from guard_world import BAD, FRESH, JS, POPULAR, PY, TAIL, guard_sources, world_registry
from hypothesis import given, settings
from hypothesis import strategies as st
from sg_support import NOW

from slopguard.adapters.config.policy_yaml import load_policy, parse_policy
from slopguard.adapters.memory.fakes import FixedClock, InMemoryKnownNames, InMemoryRegistry
from slopguard.application.guard import GuardService
from slopguard.application.routing import DownloadRouter
from slopguard.application.signals import (
    AGE,
    CROSS_ECOSYSTEM,
    DOWNLOADS,
    LOCKFILE_HISTORY,
    TYPOSQUAT,
)
from slopguard.bootstrap.guard import build_guard
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems
from slopguard.domain.names import PackageName
from slopguard.domain.package import PackageRef, Source
from slopguard.domain.policy import Policy
from slopguard.domain.registry import SnapshotCompleteness
from slopguard.domain.risk import Cost, Decision, RiskSignalResult, SignalId
from slopguard.domain.scoring import age_score, downloads_score, similarity_score
from slopguard.ports.guard import Mode
from slopguard.ports.registry import SourceUnavailableError
from slopguard.ports.signals import EvaluationContext

ECOSYSTEMS = EcosystemRegistry(builtin_ecosystems())
DEFAULT = load_policy(None, ECOSYSTEMS)
CLOCK = FixedClock(NOW)


def ref(name: PackageName) -> PackageRef:
    return PackageRef(name, None, Source.INSTALL_COMMAND)


def guard(registry: InMemoryRegistry | None = None, policy: Policy = DEFAULT) -> GuardService:
    return build_guard(guard_sources(registry), policy, ECOSYSTEMS, CLOCK)


async def decisions(names: Sequence[PackageName], mode: Mode = Mode.RUNTIME) -> dict[str, Decision]:
    found = await guard().assess([ref(n) for n in names], mode)
    return {a.ref.name.value: a.decision for a in found}


async def test_default_policy_separates_the_strata() -> None:
    names = [*POPULAR, TAIL, FRESH, BAD, PY.name("not-a-real-pkg")]
    got = await decisions(names)
    assert {got[n.value] for n in POPULAR} == {Decision.ALLOW}
    assert got[TAIL.value] is Decision.ALLOW
    assert got[FRESH.value] is Decision.BLOCK
    assert got[BAD.value] is Decision.BLOCK
    assert got["not-a-real-pkg"] is Decision.BLOCK


async def test_runtime_short_circuits_without_changing_decisions() -> None:
    names = [*POPULAR, TAIL, FRESH, BAD, PY.name("nope")]
    service = guard()
    runtime = await service.assess([ref(n) for n in names], Mode.RUNTIME)
    exhaustive = await service.assess([ref(n) for n in names], Mode.EXHAUSTIVE)
    assert [a.decision for a in runtime] == [a.decision for a in exhaustive]
    not_found = next(a for a in runtime if a.ref.name.value == "nope")
    assert set(not_found.skipped) >= {AGE, DOWNLOADS, TYPOSQUAT}
    assert "does not exist on the registry" in not_found.reasons[0]
    assert all(not a.skipped for a in exhaustive)


async def test_one_registry_lookup_per_name_per_run() -> None:
    registry = world_registry()
    await guard(registry).assess([ref(TAIL), ref(TAIL), ref(FRESH)], Mode.EXHAUSTIVE)
    assert registry.calls[TAIL] == 2  # one existence check + one shared history lookup
    assert registry.calls[FRESH] == 2


async def test_unreachable_registry_warns_instead_of_blocking() -> None:
    found = await guard(world_registry(offline=True)).assess([ref(TAIL)])
    assert found[0].decision is Decision.WARN
    assert any("unreachable" in r for r in found[0].reasons)


async def test_typosquat_and_cross_ecosystem_signals() -> None:
    service = guard()
    squat, cross = PY.name("reqeusts"), PY.name("express")
    found = await service.assess([ref(squat), ref(cross)], Mode.EXHAUSTIVE)
    scores = {a.ref.name.value: {r.signal: r for r in a.results} for a in found}
    assert scores["reqeusts"][TYPOSQUAT].score >= 0.6
    assert "requests" in scores["reqeusts"][TYPOSQUAT].reason
    assert scores["express"][CROSS_ECOSYSTEM].score > 0
    assert scores["express"][TYPOSQUAT].score == 0


async def test_allow_list_and_snapshot_fast_path() -> None:
    policy = parse_policy(
        "version: 1\nweights: {age: 1}\nthresholds: {warn: 0.3, block: 0.6}\n"
        "allow_list: [{ecosystem: pypi, name: Fresh_Squat}]\n",
        ECOSYSTEMS,
    )
    found = await guard(policy=policy).assess([ref(FRESH)])
    assert found[0].allow_listed
    assert found[0].decision is Decision.ALLOW
    registry = world_registry()
    sources = guard_sources(registry)
    known = InMemoryKnownNames(frozenset({TAIL}))
    fast = build_guard(replace(sources, known=known), DEFAULT, ECOSYSTEMS, CLOCK)
    await fast.assess([ref(TAIL)], Mode.EXHAUSTIVE)
    assert registry.calls[TAIL] == 1  # history only; existence came from the snapshot


@pytest.mark.parametrize("level", list(SnapshotCompleteness))
async def test_absence_from_a_snapshot_is_confirmed_online(level: SnapshotCompleteness) -> None:
    registry = world_registry()
    known = InMemoryKnownNames(frozenset({TAIL}), {PY.id: level})
    guarded = build_guard(replace(guard_sources(registry), known=known), DEFAULT, ECOSYSTEMS, CLOCK)
    ghost = PY.name("not-in-snapshot-or-registry")
    found = {a.ref.name: a for a in await guarded.assess([ref(FRESH), ref(ghost)], Mode.EXHAUSTIVE)}
    assert registry.calls[FRESH] == 2  # existence and history both went to the registry
    assert registry.calls[ghost] >= 1  # the registry, not the snapshot, said NOT_FOUND
    assert "does not exist on the registry" in found[ghost].reasons


def test_policy_validation() -> None:
    with pytest.raises(ValueError, match="unregistered"):
        guard(
            policy=parse_policy(
                "version: 1\nweights: {bogus: 1}\nthresholds: {warn: 0.1, block: 0.2}\n", ECOSYSTEMS
            )
        )
    with pytest.raises(ValueError, match="extra"):
        parse_policy(
            "version: 1\nweights: {age: 1}\nthresholds: {warn: 0.1, block: 0.2}\nsurprise: 1\n",
            ECOSYSTEMS,
        )
    with pytest.raises(ValueError, match="too large"):
        parse_policy("#" * 300_000, ECOSYSTEMS)


def test_policy_file_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "p.yaml"
    path.write_text(
        "version: 1\nweights: {downloads: 2}\nthresholds: {warn: 0.2, block: 0.9}\n", "utf-8"
    )
    policy = load_policy(path, ECOSYSTEMS)
    assert policy.weight(DOWNLOADS) == 2
    assert policy.failure_modes.on_unavailable is Decision.WARN


async def test_download_router_batches_per_ecosystem() -> None:
    registry = world_registry()
    router = DownloadRouter({PY.id: registry})
    counts = await router.downloads([TAIL, JS.name("express")])
    assert set(counts) == {TAIL}


@pytest.mark.parametrize(
    ("days", "expected"), [(None, 1.0), (1, 1.0), (10, 0.7), (60, 0.4), (200, 0.15), (900, 0.0)]
)
def test_age_score(days: int | None, expected: float) -> None:
    assert age_score(None if days is None else timedelta(days=days)) == expected


@given(st.floats(min_value=0, max_value=1e9), st.floats(min_value=0, max_value=1e9))
def test_downloads_score_is_bounded_and_monotonic(a: float, b: float) -> None:
    low, high = sorted((a, b))
    assert 0.0 <= downloads_score(high) <= downloads_score(low) <= 1.0


def test_similarity_score_floor() -> None:
    assert similarity_score(0.5, 1) == 0.0
    assert similarity_score(1.0, 1) == 1.0


@dataclass(frozen=True)
class FixedSignal:
    signal: SignalId
    scores: Mapping[str, float]
    cost: Cost = Cost.LOCAL

    @property
    def id(self) -> SignalId:
        return self.signal

    async def evaluate(
        self, refs: Sequence[PackageRef], context: EvaluationContext
    ) -> Mapping[PackageRef, RiskSignalResult]:
        del context
        return {r: RiskSignalResult(self.signal, self.scores[r.name.value], "x") for r in refs}


class BrokenSignal:
    @property
    def id(self) -> SignalId:
        return SignalId("broken")

    @property
    def cost(self) -> Cost:
        return Cost.NETWORK

    async def evaluate(
        self, refs: Sequence[PackageRef], context: EvaluationContext
    ) -> Mapping[PackageRef, RiskSignalResult]:
        del refs, context
        raise SourceUnavailableError


IDS = [SignalId(f"s{i}") for i in range(4)]
unit = st.floats(min_value=0, max_value=1)


@settings(max_examples=150, deadline=None)
@given(
    weights=st.lists(st.floats(min_value=0, max_value=5), min_size=4, max_size=4).filter(
        lambda w: sum(w) > 0
    ),
    scores=st.lists(st.lists(unit, min_size=4, max_size=4), min_size=1, max_size=6),
    thresholds=st.tuples(unit, unit).map(sorted),
)
async def test_short_circuit_never_changes_a_decision(
    weights: list[float], scores: list[list[float]], thresholds: list[float]
) -> None:
    names = [PY.name(f"pkg{i}") for i in range(len(scores))]
    signals = [
        FixedSignal(sid, {n.value: row[i] for n, row in zip(names, scores, strict=True)})
        for i, sid in enumerate(IDS)
    ]
    policy = Policy(dict(zip(IDS, weights, strict=True)), thresholds[0], thresholds[1])
    service = GuardService([], signals, policy, CLOCK)
    refs = [ref(n) for n in names]
    runtime = await service.assess(refs, Mode.RUNTIME)
    exhaustive = await service.assess(refs, Mode.EXHAUSTIVE)
    assert [a.decision for a in runtime] == [a.decision for a in exhaustive]


async def test_a_failing_signal_is_unavailable_not_fatal() -> None:
    policy = Policy({SignalId("broken"): 1.0}, 0.5, 0.9)
    found = await GuardService([], [BrokenSignal()], policy, CLOCK).assess([ref(TAIL)])
    assert found[0].decision is Decision.ALLOW
    assert found[0].results[0].status.value == "unavailable"


async def test_missing_project_history_makes_the_lockfile_signal_unavailable() -> None:
    sources = replace(guard_sources(), lockfile=_NoHistory())
    guard = build_guard(sources, DEFAULT, ECOSYSTEMS, CLOCK)
    (assessment,) = await guard.assess([ref(POPULAR[0])], Mode.EXHAUSTIVE)
    lockfile = next(r for r in assessment.results if r.signal == LOCKFILE_HISTORY)
    assert lockfile.reason == "no project history"


class _NoHistory:
    def seen_before(self, name: PackageName) -> bool | None:
        assert name.value
        return None
