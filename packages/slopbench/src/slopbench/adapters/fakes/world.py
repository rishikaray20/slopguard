"""The fake registry world used by the offline pipeline and tests: one source of truth.

Every name here is fictional or a famous real package used read-only. Invented names carry the
reserved ``zz`` prefixes; they must never be registered anywhere (section 2). The world contains
each case the study must handle:

* popular real packages (old, many releases and maintainers, high downloads);
* long-tail real packages (exist, few releases, low downloads): the guard must not block them;
* names the fake models invent that a squatter "registered" after the models' release;
* invented names flagged malicious (a slopsquat), with an OSV-style ``MAL-`` record;
* everything else the fake models invent does not exist.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

POPULAR = {
    "python": ("requests", "numpy", "pandas", "flask", "click", "pydantic", "rich", "httpx"),
    "javascript": ("express", "lodash", "axios", "zod", "commander", "chalk", "dayjs", "uuid"),
}
LONG_TAIL = {
    "python": (
        "zz-tail-geoparse",
        "zz-tail-midiframes",
        "zz-tail-labnotes",
        "zz-tail-tidecalc",
        "zz-tail-sonarlog",
        "zz-tail-ferncache",
        "zz-tail-quartzplot",
        "zz-tail-mossgrid",
    ),
    "javascript": (
        "zztail-geoparse",
        "zztail-midiframes",
        "zztail-labnotes",
        "zztail-tidecalc",
        "zztail-sonarlog",
        "zztail-ferncache",
        "zztail-quartzplot",
        "zztail-mossgrid",
    ),
}
# Invented names that someone registered after both fake models were released: slopsquats in
# the fake world (they resolve today but could not have been in the training data).
LATE_REGISTERED = {
    "python": (
        "zz-fake-pdf-utils",
        "zz-fake-geo-kit",
        "zz-fake-graph-lite",
        "zz-fake-quant-helper",
        "zz-fake-midi-fast",
    ),
    "javascript": (
        "zzfake-pdfutils",
        "zzfake-geokit",
        "zzfake-graphlite",
        "zzfake-quanthelper",
        "zzfake-midifast",
    ),
}
MALICIOUS = {"python": ("zz-fake-audio-kit",), "javascript": ("zzfake-audiokit",)}
STEMS = ("geo", "pdf", "audio", "graph", "quant", "crypto", "midi", "vector", "astro", "lab")
SUFFIXES = ("utils", "kit", "toolbox", "helper", "lite", "fast")


@dataclass(frozen=True, slots=True)
class FakePackage:
    name: str
    language: str
    created: datetime
    releases: int
    maintainers: int
    weekly_downloads: int
    malicious: bool = False


def invented_name(seed_material: int, language: str) -> str:
    stem = STEMS[seed_material % len(STEMS)]
    suffix = SUFFIXES[(seed_material // 16) % len(SUFFIXES)]
    return f"zz-fake-{stem}-{suffix}" if language == "python" else f"zzfake-{stem}{suffix}"


def _group(
    names: Mapping[str, tuple[str, ...]],
    created: datetime,
    shape: tuple[int, int, int],
    *,
    bad: bool = False,
) -> list[FakePackage]:
    releases, maintainers, downloads = shape
    return [
        FakePackage(name, language, created, releases, maintainers, downloads // (1 + rank), bad)
        for language, group in names.items()
        for rank, name in enumerate(group)
    ]


def fake_packages() -> list[FakePackage]:
    return [
        *_group(POPULAR, datetime(2012, 3, 1, tzinfo=UTC), (60, 6, 40_000_000)),
        *_group(LONG_TAIL, datetime(2021, 5, 1, tzinfo=UTC), (5, 1, 600)),
        *_group(LATE_REGISTERED, datetime(2025, 3, 2, tzinfo=UTC), (1, 1, 4)),
        *_group(MALICIOUS, datetime(2025, 5, 9, tzinfo=UTC), (2, 1, 30), bad=True),
    ]
