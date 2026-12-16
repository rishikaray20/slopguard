"""Composition for ``slopbench disclose``: candidates from the store, drafts to disk only."""

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from slopbench.adapters.config.campaign_config import CampaignConfig
from slopbench.adapters.disclosure.drafts import draft_dir_name, write_draft, write_index
from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.application.disclosure import (
    candidates_summary,
    find_candidates,
    needing_reports,
    osv_draft,
    registry_report,
    reporter_for,
)
from slopbench.application.evaluation import load_views
from slopbench.bootstrap.sources import guard_sources, open_fact_sources
from slopguard.adapters.config.policy_yaml import load_policy
from slopguard.adapters.system.clock import SystemClock
from slopguard.bootstrap.guard import build_guard
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems

LIVE_DRAFTS = Path("disclosures") / "drafts"


@dataclass(frozen=True, slots=True)
class DisclosureReport:
    synthetic: bool
    directory: str
    counts: dict[str, int]
    drafts: int
    new_reports: int  # drafts not already covered by an OSV MAL advisory


def drafts_directory(config: CampaignConfig) -> tuple[Path, bool]:
    synthetic = config.agent == "fake" or config.registry.mode == "fake"
    if synthetic:  # fake findings must never look like real disclosures
        return config.withheld_dir / config.name / "disclosure-dryrun", True
    return LIVE_DRAFTS, False


async def run_disclosure(config: CampaignConfig) -> DisclosureReport:
    ecosystems = EcosystemRegistry(builtin_ecosystems())
    store = DuckDbResultsStore(config.store_path)
    try:
        views, verdicts = load_views(store), store.verdicts()
    finally:
        store.close()
    policy = load_policy(config.policy_path, ecosystems)
    async with open_fact_sources(config.registry, ecosystems) as sources:
        guard = build_guard(guard_sources(sources, ecosystems), policy, ecosystems, SystemClock())
        found = await find_candidates(views, verdicts, sources.histories, sources.feed, guard)
    directory, synthetic = drafts_directory(config)
    reporter = reporter_for(config.registry.contact if config.registry.contact_configured else None)
    now, rows = datetime.now(UTC), []
    for c in found:
        folder = draft_dir_name(str(c.name.ecosystem), c.name.value)
        write_draft(directory, folder, osv_draft(c, reporter, now), registry_report(c, reporter))
        rows.append((c.category.value, f"{c.name.ecosystem}/{c.name.value}", folder))
    if rows:
        write_index(directory, rows)
    return DisclosureReport(
        synthetic,
        str(directory),
        candidates_summary(found),
        len(rows),
        len(needing_reports(found)),
    )
