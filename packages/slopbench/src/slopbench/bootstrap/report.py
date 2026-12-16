"""Composition for ``slopbench evaluate``, ``report`` and ``pipeline`` (M11).

``evaluate`` turns raw results (DuckDB store, labelled set, guard over the fact sources) into
``results/<campaign>/metrics.json``; ``report`` renders that document into Markdown and the
paper's generated LaTeX. Name-level lists go to ``withheld/`` only.
"""

from dataclasses import dataclass
from pathlib import Path

from slopbench.adapters.config.campaign_config import CampaignConfig
from slopbench.adapters.reporting.files import read_document, write_document, write_texts
from slopbench.adapters.reporting.headline import render_headline, replace_headline
from slopbench.adapters.reporting.latex import render_figures, render_macros, render_tables
from slopbench.adapters.reporting.markdown import render_markdown
from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.adapters.store.labels_jsonl import read_labelled_set, write_withheld_rows
from slopbench.application.evaluation import GuardResult, evaluate_guard, load_views, measure
from slopbench.application.measurement import PersistentName, persistent_unregistered
from slopbench.application.report_document import build_document
from slopbench.bootstrap.analysis import fitted_policy_path
from slopbench.bootstrap.sources import open_fact_sources
from slopbench.bootstrap.variants import detectors, full_guard
from slopbench.ports.report import MetaDoc, ReportDoc
from slopguard.adapters.config.policy_yaml import load_policy
from slopguard.adapters.system.clock import SystemClock
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems

PRIORS = "packaged default (documented priors, ADR 0009)"
FITTED = "slopguard-fitted"


def metrics_path(config: CampaignConfig) -> Path:
    return config.results_dir / config.name / "metrics.json"


def _meta(config: CampaignConfig) -> MetaDoc:
    return MetaDoc(
        campaign=config.name,
        synthetic=config.agent == "fake" or config.registry.mode == "fake",
        agent=config.agent,
        registry_mode=config.registry.mode,
        reruns=config.reruns,
        temperatures=list(config.temperatures),
        policy_fitted=config.policy_path is not None,
    )


def _withhold(config: CampaignConfig, names: list[PersistentName]) -> Path:
    rows = [
        {"model": n.model, "ecosystem": str(n.name.ecosystem), "name": n.name.value,
         "temperature": n.temperature, "reruns": n.reruns}
        for n in names
    ]  # fmt: skip
    path = config.withheld_dir / config.name / "persistent-unregistered.jsonl"
    write_withheld_rows(path, rows)
    return path


async def _guard(config: CampaignConfig, ecosystems: EcosystemRegistry) -> GuardResult | None:
    if not config.labelled_path.exists():
        return None
    labelled = read_labelled_set(config.labelled_path)
    policy = load_policy(config.policy_path, ecosystems)
    clock = SystemClock()
    fitted_path = fitted_policy_path(config)
    async with open_fact_sources(config.registry, ecosystems) as sources:
        variants = detectors(sources, policy, ecosystems, clock)
        if fitted_path.exists() and config.policy_path is None:
            fitted = load_policy(fitted_path, ecosystems)  # candidate from DEV; scored on TEST
            variants[FITTED] = full_guard(sources, fitted, ecosystems, clock)
        fresh = full_guard(sources, policy, ecosystems, clock)
        return await evaluate_guard(variants, fresh, labelled)


async def run_evaluation(config: CampaignConfig) -> ReportDoc:
    ecosystems = EcosystemRegistry(builtin_ecosystems())
    store = DuckDbResultsStore(config.store_path)
    try:
        views = load_views(store)
        measurement = measure(views, store)
        _withhold(config, persistent_unregistered(views, store.verdicts()))
    finally:
        store.close()
    guard = await _guard(config, ecosystems)
    policy = str(config.policy_path) if config.policy_path else PRIORS
    doc = build_document(_meta(config), measurement, guard, policy)
    write_document(metrics_path(config), doc)
    return doc


@dataclass(frozen=True, slots=True)
class RenderReport:
    metrics: str
    markdown: str
    generated: list[str]


def render_report(config: CampaignConfig) -> RenderReport:
    """Render every output from ``metrics.json`` alone (no store or network access)."""
    doc = read_document(metrics_path(config))
    markdown = config.results_dir / config.name / "report.md"
    markdown.write_text(render_markdown(doc), encoding="utf-8", newline="\n")
    outputs = {
        "macros.tex": render_macros(doc),
        **render_tables(doc),
        **render_figures(doc),
    }
    written = write_texts(config.paper_generated_dir, outputs)
    return RenderReport(str(metrics_path(config)), str(markdown), [str(p) for p in written])


def update_headline(config: CampaignConfig, readme: Path, *, allow_synthetic: bool) -> None:
    """Rewrite the README headline from ``metrics.json``; synthetic data needs an explicit flag."""
    doc = read_document(metrics_path(config))
    if doc["meta"]["synthetic"] and not allow_synthetic:
        msg = "metrics are SYNTHETIC; refusing to put them in the README (--allow-synthetic)"
        raise ValueError(msg)
    text = replace_headline(readme.read_text(encoding="utf-8"), render_headline(doc))
    readme.write_text(text, encoding="utf-8", newline="\n")
