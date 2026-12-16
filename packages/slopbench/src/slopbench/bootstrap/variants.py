"""Guard variants for evaluation: the full guard, two baselines and one ablation per signal."""

from slopbench.application.guard_metrics import AssessorDetector, Detector, ExistenceOnly
from slopbench.bootstrap.sources import FactSources, guard_sources
from slopguard.application.guard import GuardService
from slopguard.application.signals import TYPOSQUAT
from slopguard.bootstrap.guard import build_signals
from slopguard.domain.ecosystem import EcosystemRegistry
from slopguard.domain.policy import Policy
from slopguard.ports.signals import RiskSignal
from slopguard.ports.storage import Clock

FULL = "slopguard"


def full_guard(
    sources: FactSources, policy: Policy, ecosystems: EcosystemRegistry, clock: Clock
) -> Detector:
    hard, soft = build_signals(guard_sources(sources, ecosystems), policy, ecosystems)
    return AssessorDetector(GuardService(hard, soft, policy, clock))


def _typosquat_only(policy: Policy) -> Policy:
    return Policy(
        {TYPOSQUAT: 1.0},
        policy.warn_threshold,
        policy.block_threshold,
        policy.allow_list,
        policy.failure_modes,
    )


def detectors(
    sources: FactSources, policy: Policy, ecosystems: EcosystemRegistry, clock: Clock
) -> dict[str, Detector]:
    """Every variant gets its own signals (and memo), so no variant warms another's caches."""

    def signals() -> tuple[list[RiskSignal], list[RiskSignal]]:
        return build_signals(guard_sources(sources, ecosystems), policy, ecosystems)

    found: dict[str, Detector] = {
        FULL: full_guard(sources, policy, ecosystems, clock),
        "existence-only": ExistenceOnly(sources.existence),
    }
    _, soft = signals()
    typo = [s for s in soft if s.id == TYPOSQUAT]
    found["typosquat-only"] = AssessorDetector(
        GuardService([], typo, _typosquat_only(policy), clock)
    )
    for position, signal in enumerate(signals()[0]):
        hard, soft = signals()
        hard.pop(position)
        found[f"without-{signal.id}"] = AssessorDetector(GuardService(hard, soft, policy, clock))
    for position, signal in enumerate(signals()[1]):
        if policy.weight(signal.id) == 0:
            continue
        hard, soft = signals()
        soft.pop(position)
        ablated = policy.without(signal.id)
        found[f"without-{signal.id}"] = AssessorDetector(GuardService(hard, soft, ablated, clock))
    return found
