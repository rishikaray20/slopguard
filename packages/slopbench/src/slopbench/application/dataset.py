"""Public dataset bundle: aggregate files only, checked for leaked names (ADR 0007).

The bundle is a flat set of known files plus ``MANIFEST.json`` with SHA-256 digests. Fetching
trusts only the sizes and digests pinned in the repository (``dataset_pins``, ADR 0011) and
never unpacks archives.
"""

import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from slopguard.domain.names import PackageName

PUBLIC_FILES = ("DATASET.md", "labelled-summary.json", "metrics.json", "report.md")
MANIFEST = "MANIFEST.json"
MAX_FILE_BYTES = 8 * 1024 * 1024


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def manifest(files: Mapping[str, bytes], campaign: str) -> dict[str, object]:
    return {
        "campaign": campaign,
        "files": {
            name: {"sha256": digest(data), "bytes": len(data)}
            for name, data in sorted(files.items())
        },
    }


@dataclass(frozen=True, slots=True)
class Leak:
    file: str
    name: str


def leaks(files: Mapping[str, str], names: Iterable[PackageName]) -> list[Leak]:
    """Name-level data that must stay withheld, found as whole tokens in a public file."""
    found = []
    for name in sorted({n.value for n in names}):
        # a "." continues a name only when an alphanumeric follows (so "pkg." at the end of
        # a sentence still matches, while "pkg.sub" is a different name)
        pattern = rf"(?<![A-Za-z0-9._@/-]){re.escape(name)}(?![A-Za-z0-9_/-]|\.[A-Za-z0-9])"
        token = re.compile(pattern, re.IGNORECASE)
        found += [Leak(file, name) for file, text in sorted(files.items()) if token.search(text)]
    return found


def dataset_card(campaign: str, *, synthetic: bool, runs: int, tasks: int, models: int) -> str:
    provenance = (
        "SYNTHETIC: produced by the fake agent and fake registry. It demonstrates the format "
        "only; it says nothing about real models."
        if synthetic
        else "Live campaign against local models; registry facts as of the campaign date."
    )
    return "\n".join([
        f"# Slopguard dataset: campaign `{campaign}`", "",
        provenance, "",
        f"- Runs: {runs}; tasks: {tasks}; models: {models}.",
        (
            "- Files: `metrics.json` (schema in `slopbench/ports/report.py`), `report.md`, "
            "`labelled-summary.json` (counts per stratum and split), this card and "
            "`MANIFEST.json`."
        ),
        "- License: CC BY 4.0 for these aggregate statistics (code: Apache-2.0).", "",
        "## What is withheld, and why", "",
        (
            "Package names are not published. Names that models hallucinate repeatedly and "
            "that nobody has registered yet are a ready-made target list for slopsquatting "
            "(section 2 rule 9, ADR 0007). Researchers can request name-level data for "
            "defensive work; see the README."
        ),
        "",
    ])  # fmt: skip
