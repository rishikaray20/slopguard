"""PEP 508 requirement strings to domain requirements, using ``packaging`` (never eval).

Also classifies pip arguments that are not PEP 508 strings: VCS URLs, archive URLs and local
paths become DirectReference values, which cannot be hallucinated registry names.
"""

import re

from packaging.requirements import InvalidRequirement
from packaging.requirements import Requirement as Pep508

from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.errors import DomainError
from slopguard.domain.package import (
    DirectKind,
    DirectReference,
    PackageRef,
    Requirement,
    Source,
    VersionSpec,
    redact_url,
)
from slopguard.domain.text import has_unsafe_characters
from slopguard.ports.parsing import ParseIssue

VCS_PREFIXES = ("git+", "hg+", "svn+", "bzr+")
ARCHIVE_SUFFIXES = (".whl", ".tar.gz", ".zip", ".tar.bz2", ".tgz")
_EGG = re.compile(r"[#&]egg=([A-Za-z0-9._-]+)")
MAX_ARG_LENGTH = 2048


def _direct_kind(text: str) -> DirectKind | None:
    lowered = text.lower()
    if lowered.startswith(VCS_PREFIXES):
        return DirectKind.VCS
    if lowered.startswith(("http://", "https://", "file:")):
        return DirectKind.URL
    looks_like_path = any(sep in text for sep in ("/", "\\")) or text.startswith((".", "~"))
    if looks_like_path or lowered.endswith(ARCHIVE_SUFFIXES):
        return DirectKind.PATH
    return None


def _direct(text: str, kind: DirectKind, source: Source, ecosystem: Ecosystem) -> DirectReference:
    egg = _EGG.search(text)
    name = ecosystem.name(egg.group(1)) if egg and ecosystem.is_valid(egg.group(1)) else None
    return DirectReference(ecosystem.id, kind, redact_url(text), source, name)


def _from_pep508(parsed: Pep508, source: Source, ecosystem: Ecosystem) -> Requirement:
    name = ecosystem.name(parsed.name)
    if parsed.url:
        kind = DirectKind.VCS if parsed.url.lower().startswith(VCS_PREFIXES) else DirectKind.URL
        return DirectReference(ecosystem.id, kind, redact_url(parsed.url), source, name)
    spec = VersionSpec(str(parsed.specifier)) if parsed.specifier else None
    marker = str(parsed.marker) if parsed.marker else None
    return PackageRef(name, spec, source, tuple(sorted(parsed.extras)), marker)


def parse_requirement(
    text: str, source: Source, ecosystem: Ecosystem, location: str = "argv"
) -> Requirement | ParseIssue:
    """Parse one requirement string or pip positional argument."""
    stripped = text.strip()
    if not stripped or len(stripped) > MAX_ARG_LENGTH or has_unsafe_characters(stripped):
        return ParseIssue(location, "empty, oversized or control characters in requirement")
    kind = _direct_kind(stripped)
    try:
        if kind is not None and " @ " not in stripped:
            return _direct(stripped, kind, source, ecosystem)
        return _from_pep508(Pep508(stripped), source, ecosystem)
    except (InvalidRequirement, DomainError) as exc:
        return ParseIssue(location, f"unparseable requirement: {type(exc).__name__}")
