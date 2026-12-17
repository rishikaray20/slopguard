"""Pinned dataset releases: the committed trust anchor of ``dataset-fetch`` (ADR 0011).

The repository holds a pins file (``config/dataset-pins.json``). Each release names an https
base URL and, for every bundle file, its size and SHA-256. ``dataset-fetch`` downloads only
those files and accepts a file only if both match; nothing the server sends (its own
``MANIFEST.json``, headers, content type) is trusted. ``dataset-pin`` writes the entries.
"""

import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from slopbench.application.dataset import MANIFEST, MAX_FILE_BYTES, PUBLIC_FILES, digest

PINS_SCHEMA = 1
BUNDLE_FILES = tuple(sorted((*PUBLIC_FILES, MANIFEST)))
HTTP_OK = 200
HTTP_NOT_FOUND = 404
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_RELEASE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
PINS_ABOUT = (
    "Pinned dataset releases for `slopbench dataset-fetch` (ADR 0011). A file is accepted only "
    "if its size and sha256 match. Add a release with `slopbench dataset-pin` after publishing."
)

type Getter = Callable[[str], Awaitable[tuple[int, bytes]]]


@dataclass(frozen=True, slots=True)
class PinnedFile:
    name: str
    sha256: str
    size: int


@dataclass(frozen=True, slots=True)
class PinnedRelease:
    name: str
    base_url: str
    files: tuple[PinnedFile, ...]


def _fail(message: str) -> ValueError:
    return ValueError(f"dataset pins: {message}")


def check_base_url(url: str) -> str:
    """Return ``url`` if it is an https directory URL (ends in ``/``; no credentials or query)."""
    parts = urlsplit(url)
    plain = not (parts.username or parts.password or parts.query or parts.fragment)
    if parts.scheme != "https" or not parts.hostname or not plain or not url.endswith("/"):
        msg = "base_url must be an https directory URL ending in '/' (no credentials or query)"
        raise _fail(msg)
    return url


def _sha256(meta: Mapping[object, object]) -> str | None:
    sha = meta.get("sha256")
    return sha if isinstance(sha, str) and _SHA256.fullmatch(sha) else None


def _size(meta: Mapping[object, object]) -> int | None:
    size = meta.get("bytes")
    if isinstance(size, bool) or not isinstance(size, int):
        return None
    return size if 0 <= size <= MAX_FILE_BYTES else None


def _pinned_file(name: object, meta: object) -> PinnedFile:
    fields = meta if isinstance(meta, dict) else {}
    sha, size = _sha256(fields), _size(fields)
    if name not in BUNDLE_FILES or sha is None or size is None:
        msg = f"unexpected or malformed file entry {str(name)[:60]!r}"
        raise _fail(msg)
    return PinnedFile(str(name), sha, size)


def _release(name: object, entry: object) -> PinnedRelease:
    files = entry.get("files") if isinstance(entry, dict) else None
    url = entry.get("base_url") if isinstance(entry, dict) else None
    if not isinstance(name, str) or not _RELEASE.fullmatch(name) or not isinstance(url, str):
        msg = f"malformed release {str(name)[:60]!r}"
        raise _fail(msg)
    if not isinstance(files, dict) or sorted(files) != list(BUNDLE_FILES):
        msg = f"release {name!r} must pin exactly {', '.join(BUNDLE_FILES)}"
        raise _fail(msg)
    pinned = tuple(_pinned_file(f, meta) for f, meta in sorted(files.items()))
    return PinnedRelease(name, check_base_url(url), pinned)


def parse_pins(document: object) -> dict[str, PinnedRelease]:
    releases = document.get("releases") if isinstance(document, dict) else None
    if not isinstance(document, dict) or document.get("schema_version") != PINS_SCHEMA:
        msg = f"expected schema_version {PINS_SCHEMA}"
        raise _fail(msg)
    if not isinstance(releases, dict):
        msg = "no releases table"
        raise _fail(msg)
    return {name: _release(name, entry) for name, entry in releases.items()}


def pinned_release(pins: Mapping[str, PinnedRelease], name: str) -> PinnedRelease:
    """Return the release to fetch; refuse clearly while nothing (or not it) is pinned."""
    if not pins:
        msg = (
            "no dataset release is pinned yet, so there is nothing to fetch. The owner pins one "
            "after publishing it (slopbench dataset-pin; DEFERRED D15)"
        )
        raise ValueError(msg)
    if name not in pins:
        msg = f"release {name[:60]!r} is not pinned (pinned: {', '.join(sorted(pins))})"
        raise ValueError(msg)
    return pins[name]


def check_file(pin: PinnedFile, body: bytes) -> None:
    """Accept a downloaded file only if its size and SHA-256 equal the pinned values."""
    if len(body) != pin.size:
        msg = f"{pin.name}: {len(body)} bytes, but the pin says {pin.size}"
        raise ValueError(msg)
    if digest(body) != pin.sha256:
        msg = f"{pin.name}: sha256 does not match the pinned value"
        raise ValueError(msg)


async def fetch_release(release: PinnedRelease, get: Getter) -> dict[str, bytes]:
    """Download every pinned file of ``release`` and verify it; any mismatch aborts."""
    files: dict[str, bytes] = {}
    for pin in release.files:
        status, body = await get(release.base_url + pin.name)
        if status != HTTP_OK:
            hint = " (wrong tag or asset name in the pin?)" if status == HTTP_NOT_FOUND else ""
            msg = f"{pin.name}: the release host answered HTTP {status}{hint}"
            raise ValueError(msg)
        check_file(pin, body)
        files[pin.name] = body
    return files


def pin_entry(base_url: str, files: Mapping[str, bytes]) -> dict[str, object]:
    """Return the pins-file entry for a bundle that will be served from ``base_url``."""
    if sorted(files) != list(BUNDLE_FILES):
        msg = f"a bundle must hold exactly {', '.join(BUNDLE_FILES)}"
        raise ValueError(msg)
    return {
        "base_url": check_base_url(base_url),
        "files": {
            name: {"sha256": digest(data), "bytes": len(data)}
            for name, data in sorted(files.items())
        },
    }


def with_release(
    document: Mapping[str, object], name: str, entry: Mapping[str, object]
) -> dict[str, object]:
    """Return the pins document with ``name`` added or replaced (validated as a whole)."""
    if document:
        parse_pins(document)  # never build on a malformed file
    current = document.get("releases")
    releases = dict(current) if isinstance(current, dict) else {}
    releases[name] = dict(entry)
    updated: dict[str, object] = {
        "about": PINS_ABOUT,
        "schema_version": PINS_SCHEMA,
        "releases": dict(sorted(releases.items())),
    }
    parse_pins(updated)
    return updated
