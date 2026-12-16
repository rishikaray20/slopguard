"""``slopbench dataset-export`` and ``dataset-fetch`` (aggregate files only, ADR 0007)."""

import json
from importlib.metadata import version
from pathlib import Path

from slopbench.adapters.config.campaign_config import CampaignConfig
from slopbench.adapters.reporting.files import read_document
from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.application.dataset import (
    MANIFEST,
    PUBLIC_FILES,
    check_digest,
    dataset_card,
    expected_files,
    leaks,
    manifest,
)
from slopbench.bootstrap.report import metrics_path
from slopguard.adapters.http.fetcher import HttpFetcher, HttpSettings, LazyClient
from slopguard.bootstrap.registries import user_agent
from slopguard.domain.names import PackageName
from slopguard.domain.verdict import HallucinationVerdict

WITHHELD_VERDICTS = frozenset({
    HallucinationVerdict.NOT_FOUND,
    HallucinationVerdict.REGISTERED_AFTER_MODEL_RELEASE,
    HallucinationVerdict.INVALID_NAME,
    HallucinationVerdict.KNOWN_MALICIOUS,
})  # fmt: skip


def _sensitive_names(config: CampaignConfig) -> set[PackageName]:
    store = DuckDbResultsStore(config.store_path)
    try:
        return {name for (_, name), v in store.verdicts().items() if v in WITHHELD_VERDICTS}
    finally:
        store.close()


def export_dataset(config: CampaignConfig, destination: Path) -> Path:
    """Copy the aggregate files into a bundle; refuse if any withheld name appears in them."""
    doc = read_document(metrics_path(config))
    m = doc["measurement"]
    results = config.results_dir / config.name
    texts = {
        "metrics.json": metrics_path(config).read_text(encoding="utf-8"),
        "report.md": (results / "report.md").read_text(encoding="utf-8"),
        "labelled-summary.json": (results / "labelled-summary.json").read_text(encoding="utf-8"),
        "DATASET.md": dataset_card(
            config.name, synthetic=doc["meta"]["synthetic"], runs=m["runs"], tasks=m["tasks"],
            models=len(m["models"]),
        ),
    }  # fmt: skip
    found = leaks(texts, _sensitive_names(config))
    if found:
        msg = f"refusing to export: {len(found)} withheld name(s) appear in public files"
        raise ValueError(msg)
    target = destination / config.name
    target.mkdir(parents=True, exist_ok=True)
    data = {name: texts[name].encode("utf-8") for name in PUBLIC_FILES}
    for name, content in data.items():
        (target / name).write_bytes(content)
    (target / MANIFEST).write_text(
        json.dumps(manifest(data, config.name), indent=2) + "\n", "utf-8"
    )
    return target


async def download_dataset(base_url: str, contact: str) -> dict[str, bytes]:
    """Download a published bundle: HTTPS, known file names, SHA-256 checked, no archives."""
    if not base_url.startswith("https://"):
        msg = "dataset base URL must use https://"
        raise ValueError(msg)
    base = base_url.rstrip("/") + "/"
    settings = HttpSettings(user_agent(version("slopguard"), contact))
    client = LazyClient(settings)
    fetcher = HttpFetcher(client, settings)
    try:
        reply = await fetcher.get(base + MANIFEST)
        if reply.status != 200:  # noqa: PLR2004 - HTTP OK
            msg = f"MANIFEST.json answered HTTP {reply.status}"
            raise ValueError(msg)
        expected = expected_files(reply.json())
        files = {}
        for name in sorted(expected):
            body = (await fetcher.get(base + name)).body
            check_digest(name, body, expected)
            files[name] = body
        return files
    finally:
        await client.aclose()


def save_files(destination: Path, files: dict[str, bytes]) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    written = []
    for name, body in sorted(files.items()):
        target = destination / Path(name).name  # names were checked against PUBLIC_FILES
        target.write_bytes(body)
        written.append(target)
    return written
