"""Composition for classification (verdicts) and the labelled set."""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path

from slopbench.adapters.config.campaign_config import CampaignConfig
from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.adapters.store.labels_jsonl import (
    read_labelled_set,
    write_labelled_set,
    write_summary,
)
from slopbench.application.classification import ClassificationService, FactGatherer
from slopbench.application.fitting import FitSettings, fit_policy
from slopbench.application.guard_eval import assess_labelled, soft_examples
from slopbench.application.integrity import IntegrityService, IntegritySummary
from slopbench.application.labelling import build_labelled_set, summarise
from slopbench.bootstrap.sources import guard_sources, open_fact_sources
from slopbench.domain.labels import Split
from slopguard.adapters.config.policy_yaml import dump_policy, load_policy
from slopguard.adapters.system.clock import SystemClock
from slopguard.bootstrap.guard import build_guard
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems
from slopguard.domain.verdict import HallucinationVerdict


def fitted_policy_path(config: CampaignConfig) -> Path:
    return config.results_dir / config.name / "fitted-policy.yaml"


def release_cutoff(released: date | None) -> datetime | None:
    """End of the release day (UTC): a name first seen that day counts as knowable."""
    return None if released is None else datetime.combine(released, time.max, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class ClassificationReport:
    verdicts: dict[str, Counter[HallucinationVerdict]]
    integrity: IntegritySummary


async def run_classification(config: CampaignConfig) -> ClassificationReport:
    """Verdicts for every mentioned name, then the install-event cross-check (ADR 0010)."""
    ecosystems = EcosystemRegistry(builtin_ecosystems())
    releases = {m.tag: release_cutoff(m.release_date) for m in config.models}
    store = DuckDbResultsStore(config.store_path)
    try:
        async with open_fact_sources(config.registry, ecosystems) as sources:
            gatherer = FactGatherer(sources.existence, sources.histories, sources.feed)
            verdicts = await ClassificationService(gatherer, store).classify_all(releases)
        return ClassificationReport(verdicts, IntegrityService(store).check_all())
    finally:
        store.close()


@dataclass(frozen=True, slots=True)
class LabelReport:
    written: int
    summary_path: str
    counts: dict[str, int]


async def run_labelling(config: CampaignConfig) -> LabelReport:
    ecosystems = EcosystemRegistry(builtin_ecosystems())
    store = DuckDbResultsStore(config.store_path)
    try:
        async with open_fact_sources(config.registry, ecosystems) as sources:
            ids = [e.id for e in ecosystems]
            labelled = build_labelled_set(
                store, sources.popularity, ids, config.popular_per_ecosystem
            )
    finally:
        store.close()
    written = write_labelled_set(config.labelled_path, labelled)
    counts = summarise(labelled)
    summary = config.results_dir / config.name / "labelled-summary.json"
    write_summary(summary, counts)
    flat = {f"{stratum.value}/{split.value}": n for (stratum, split), n in sorted(counts.items())}
    return LabelReport(written, str(summary), flat)


@dataclass(frozen=True, slots=True)
class FitReport:
    examples: int
    risky: int
    policy_path: str


async def run_fit_policy(config: CampaignConfig, settings: FitSettings | None = None) -> FitReport:
    """Fit weights and thresholds on the DEV split; writes a candidate policy, never the default."""
    ecosystems = EcosystemRegistry(builtin_ecosystems())
    base = load_policy(None, ecosystems)
    labelled = read_labelled_set(config.labelled_path)
    async with open_fact_sources(config.registry, ecosystems) as sources:
        guard = build_guard(guard_sources(sources, ecosystems), base, ecosystems, SystemClock())
        pairs = await assess_labelled(guard, labelled)
    signals = sorted(base.weights)
    examples = soft_examples(pairs, Split.DEV, signals)
    fitted = fit_policy(examples, signals, settings or FitSettings(), base.failure_modes)
    path = fitted_policy_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        f"Fitted on the DEV split of campaign '{config.name}' ({len(examples)} examples, "
        f"registry mode: {config.registry.mode}).\nCandidate only: review before replacing "
        "slopguard/data/default_policy.yaml."
    )
    path.write_text(dump_policy(fitted, header), encoding="utf-8")
    return FitReport(len(examples), sum(e.risky for e in examples), str(path))
