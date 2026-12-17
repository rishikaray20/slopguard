"""``dataset-export``, ``dataset-pin`` and ``dataset-fetch`` (aggregates only; ADR 0007, 0011)."""

import json
import re
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urlsplit

from slopbench.adapters.config.campaign_config import CampaignConfig
from slopbench.adapters.reporting.files import read_document
from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.application.dataset import (
    MANIFEST,
    MAX_FILE_BYTES,
    PUBLIC_FILES,
    dataset_card,
    leaks,
    manifest,
)
from slopbench.application.dataset_pins import (
    Getter,
    PinnedRelease,
    fetch_release,
    parse_pins,
    pin_entry,
    pinned_release,
    with_release,
)
from slopbench.bootstrap.report import metrics_path
from slopguard.adapters.http.fetcher import (
    MAX_REDIRECTS,
    HttpFetcher,
    HttpSettings,
    LazyClient,
    RedirectPolicy,
    protect_signed_urls,
)
from slopguard.bootstrap.registries import user_agent
from slopguard.domain.names import PackageName
from slopguard.domain.verdict import HallucinationVerdict
from slopguard.ports.registry import SourceUnavailableError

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


# Per source host, the exact hosts its redirects may lead to, and the URL shape it must have.
# GitHub: a tagged release download answers 302 to release-assets.githubusercontent.com with a
# signed query (docs/verification/github-release-downloads.md, GR1/GR9). No wildcard, and not
# objects.githubusercontent.com or github-releases.githubusercontent.com (fail closed, GR14).
# Every other https host may redirect only to itself.
@dataclass(frozen=True, slots=True)
class DownloadSource:
    path: re.Pattern[str]
    redirect_hosts: frozenset[str]
    shape: str


SOURCES = {
    "github.com": DownloadSource(
        re.compile(r"/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/releases/download/[^/]+/"),
        frozenset({"release-assets.githubusercontent.com"}),
        "https://github.com/OWNER/REPO/releases/download/TAG/ (a pinned tag, not latest)",
    ),
}


def redirect_policy(base_url: str) -> RedirectPolicy:
    """Return the redirect allow-list for one pinned release, chosen by its host."""
    parts = urlsplit(base_url)
    source = SOURCES.get(parts.hostname or "")
    if source is None:
        return RedirectPolicy()
    if not source.path.fullmatch(parts.path):
        msg = f"a {parts.hostname} dataset URL must look like {source.shape}"
        raise ValueError(msg)
    return RedirectPolicy(source.redirect_hosts, MAX_REDIRECTS)


def load_pins(path: Path) -> dict[str, PinnedRelease]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        msg = f"no dataset pins file at {path}"
        raise ValueError(msg) from None
    return parse_pins(document)


def _getter(fetcher: HttpFetcher) -> Getter:
    async def get(url: str) -> tuple[int, bytes]:
        reply = await fetcher.get(url)
        return reply.status, reply.body

    return get


async def download_dataset(pins: Path, release_name: str, contact: str) -> dict[str, bytes]:
    """Download a pinned release: https, allow-listed redirects, size and SHA-256 checked."""
    release = pinned_release(load_pins(pins), release_name)
    redirects = redirect_policy(release.base_url)
    settings = HttpSettings(user_agent(version("slopguard"), contact), max_bytes=MAX_FILE_BYTES)
    client = LazyClient(settings)
    fetcher = HttpFetcher(client, settings, redirects=redirects)
    protect_signed_urls()
    try:
        return await fetch_release(release, _getter(fetcher))
    except SourceUnavailableError as exc:  # its messages carry hosts only, never a query
        msg = f"download failed: {exc}"
        raise ValueError(msg) from None
    finally:
        await client.aclose()


def pin_bundle(bundle: Path, base_url: str, pins: Path, name: str | None = None) -> str:
    """Add (or replace) the pin of an exported bundle that will be served from ``base_url``."""
    redirect_policy(base_url)  # refuse a URL shape the downloader would refuse
    release = name or bundle.name
    files = {}
    for path in sorted(bundle.iterdir()):
        if path.stat().st_size > MAX_FILE_BYTES:
            msg = f"{path.name} is larger than {MAX_FILE_BYTES} bytes"
            raise ValueError(msg)
        files[path.name] = path.read_bytes()
    document = json.loads(pins.read_text(encoding="utf-8")) if pins.exists() else {}
    if not isinstance(document, dict):
        msg = f"{pins} is not a pins document"
        raise ValueError(msg)  # noqa: TRY004 - malformed input, reported as a usage error
    updated = with_release(document, release, pin_entry(base_url, files))
    pins.write_text(json.dumps(updated, indent=2) + "\n", encoding="utf-8", newline="\n")
    return release


def save_files(destination: Path, files: dict[str, bytes]) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    written = []
    for name, body in sorted(files.items()):
        target = destination / Path(name).name  # names come from the pins (BUNDLE_FILES)
        target.write_bytes(body)
        written.append(target)
    return written
