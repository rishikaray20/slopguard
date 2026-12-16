"""GuardService: assess requested packages with the registered risk signals (ADR 0006).

* Hard-fact signals (existence, known-malicious) run first and may force a decision
  (failure modes). They are never skipped while a package is still undecided.
* Soft signals then run in cost order (local before network), one batch per signal over every
  package still undecided. In runtime mode a package stops as soon as its decision can no longer
  change (``ScoreAccumulator``); exhaustive mode computes every signal (used for evaluation),
  and the decision is provably identical.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from slopguard.domain.package import PackageRef
from slopguard.domain.policy import Policy, ScoreAccumulator
from slopguard.domain.risk import Decision, RiskScore, RiskSignalResult, SignalId, SignalStatus
from slopguard.ports.guard import Assessment, Mode
from slopguard.ports.registry import SourceUnavailableError
from slopguard.ports.signals import EvaluationContext, RiskSignal
from slopguard.ports.storage import Clock


@dataclass
class _State:
    accumulator: ScoreAccumulator
    results: list[RiskSignalResult] = field(default_factory=list)
    skipped: list[SignalId] = field(default_factory=list)
    forced: Decision | None = None

    def record(self, result: RiskSignalResult) -> None:
        self.results.append(result)
        if result.status is SignalStatus.UNAVAILABLE:
            self.accumulator.skip(result.signal)
        else:
            self.accumulator.add(result)
        if result.forced is not None:
            self.forced = Decision.strictest([result.forced, self.forced or Decision.ALLOW])

    @property
    def blocked(self) -> bool:
        return self.forced is Decision.BLOCK

    @property
    def settled(self) -> bool:
        return self.blocked or self.accumulator.settled() is not None


def _pending(
    states: Mapping[PackageRef, _State], *, exhaustive: bool, hard: bool
) -> list[PackageRef]:
    """Return the packages a stage must evaluate: all in exhaustive mode, else the undecided."""
    if exhaustive:
        return list(states)
    if hard:
        return [ref for ref, state in states.items() if not state.blocked]
    return [ref for ref, state in states.items() if not state.settled]


class GuardService:
    """Implements PackageAssessor."""

    def __init__(
        self,
        hard: Sequence[RiskSignal],
        soft: Sequence[RiskSignal],
        policy: Policy,
        clock: Clock,
    ) -> None:
        self._hard = tuple(hard)
        self._soft = tuple(sorted(soft, key=lambda s: s.cost.order))  # stable: keeps registry order
        unknown = set(policy.weights) - {s.id for s in self._soft}
        if unknown:
            msg = f"policy weights name unregistered signals: {sorted(map(str, unknown))}"
            raise ValueError(msg)
        self._policy = policy
        self._clock = clock

    @property
    def policy(self) -> Policy:
        return self._policy

    async def assess(
        self, refs: Iterable[PackageRef], mode: Mode = Mode.RUNTIME, as_of: datetime | None = None
    ) -> list[Assessment]:
        context = EvaluationContext(as_of or self._clock.now())
        unique = list(dict.fromkeys(refs))
        checked = [r for r in unique if r.name not in self._policy.allow_list]
        soft_ids = [s.id for s in self._soft]
        states = {ref: _State(ScoreAccumulator(self._policy, soft_ids)) for ref in checked}
        exhaustive = mode is Mode.EXHAUSTIVE
        for signal in self._hard:
            await self._stage(
                signal, _pending(states, exhaustive=exhaustive, hard=True), states, context
            )
        for signal in self._soft:
            await self._stage(
                signal, _pending(states, exhaustive=exhaustive, hard=False), states, context
            )
        return [self._finish(ref, states.get(ref)) for ref in unique]

    @staticmethod
    async def _stage(
        signal: RiskSignal,
        refs: Sequence[PackageRef],
        states: Mapping[PackageRef, _State],
        context: EvaluationContext,
    ) -> None:
        if not refs:
            return
        try:
            results = await signal.evaluate(refs, context)
        except SourceUnavailableError:
            results = {}
        for ref in refs:
            missing = RiskSignalResult(
                signal.id, 0.0, "signal unavailable", SignalStatus.UNAVAILABLE
            )
            states[ref].record(results.get(ref, missing))

    def _finish(self, ref: PackageRef, state: _State | None) -> Assessment:
        if state is None:
            empty = RiskScore(0.0, ())
            return Assessment(ref, Decision.ALLOW, empty, (), allow_listed=True)
        usable = [r for r in state.results if r.status is SignalStatus.OK]
        score = RiskScore.combine(usable, self._policy.weights)
        decisions = [self._policy.decide(score.value), state.forced or Decision.ALLOW]
        seen = {r.signal for r in state.results}
        skipped = tuple(s.id for s in self._soft if s.id not in seen)
        return Assessment(ref, Decision.strictest(decisions), score, tuple(state.results), skipped)
