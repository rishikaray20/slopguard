"""Composition for classification (verdicts) and the labelled set."""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, time

from slopbench.adapters.config.campaign_config import CampaignConfig
from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.adapters.store.labels_jsonl import write_labelled_set, write_summary
from slopbench.application.classification import ClassificationService, FactGatherer
from slopbench.application.labelling import build_labelled_set, summarise
from slopbench.bootstrap.sources import open_fact_sources
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems
from slopguard.domain.verdict import HallucinationVerdict


def release_cutoff(released: date | None) -> datetime | None:
    """End of the release day (UTC): a name first seen that day counts as knowable."""
    return None if released is None else datetime.combine(released, time.max, tzinfo=UTC)


async def run_classification(config: CampaignConfig) -> dict[str, Counter[HallucinationVerdict]]:
    ecosystems = EcosystemRegistry(builtin_ecosystems())
    releases = {m.tag: release_cutoff(m.release_date) for m in config.models}
    store = DuckDbResultsStore(config.store_path)
    try:
        async with open_fact_sources(config.registry, ecosystems) as sources:
            gatherer = FactGatherer(sources.existence, sources.histories, sources.feed)
            return await ClassificationService(gatherer, store).classify_all(releases)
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
