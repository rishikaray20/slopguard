"""npm package specs (docs/verification/installers.md; npm "package-spec").

Handles ``name``, ``name@range|tag``, scopes, aliases ``alias@npm:real@range`` (the *real*
package is what gets installed), git specs (``git+https://``, ``github:u/r``, ``u/r``),
tarball URLs, local paths and ``file:``. pnpm accepts ``pypi:name`` and ``pkg:pypi/name``
purls, which are routed to the PyPI ecosystem.
"""

import re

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

GIT_HOSTS = ("github:", "gitlab:", "bitbucket:", "gist:")
GIT_PREFIXES = ("git+", "git:", "git://", *GIT_HOSTS)
_GITHUB_SHORTHAND = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:#.*)?$")
_PYPI_PURL = re.compile(r"^(?:pypi:|pkg:pypi/)(?P<name>[^@=<>!~ ]+)(?:[@=]=?(?P<spec>.+))?$")
MAX_SPEC_LENGTH = 2048


def _split_name(spec: str) -> tuple[str, str | None]:
    at = spec.find("@", 1) if spec.startswith("@") else spec.find("@")
    return (spec, None) if at < 0 else (spec[:at], spec[at + 1 :] or None)


def _direct_kind(spec: str) -> DirectKind | None:
    lowered = spec.lower()
    if lowered.startswith(GIT_PREFIXES) or _GITHUB_SHORTHAND.fullmatch(spec):
        return DirectKind.VCS
    if lowered.startswith(("http://", "https://")):
        return DirectKind.URL
    if lowered.startswith(("file:", ".", "/", "~")) or lowered.endswith((".tgz", ".tar.gz")):
        return DirectKind.PATH
    return None


def _registry_ref(name: str, version: str | None, source: Source, npm: Ecosystem) -> Requirement:
    if version and version.startswith("npm:"):
        real, real_version = _split_name(version.removeprefix("npm:"))
        return _registry_ref(real, real_version, source, npm)
    if version and (kind := _direct_kind(version)) is not None:
        return DirectReference(npm.id, kind, redact_url(version), source, npm.name(name))
    return PackageRef(npm.name(name), VersionSpec(version) if version else None, source)


def _pypi_ref(match: re.Match[str], source: Source, pypi: Ecosystem) -> PackageRef:
    spec = match.group("spec")
    return PackageRef(pypi.name(match.group("name")), VersionSpec(spec) if spec else None, source)


def parse_npm_spec(
    spec: str, source: Source, npm: Ecosystem, pypi: Ecosystem, location: str = "argv"
) -> Requirement | ParseIssue:
    text = spec.strip()
    if not text or len(text) > MAX_SPEC_LENGTH or has_unsafe_characters(text):
        return ParseIssue(location, "empty, oversized or control characters in package spec")
    try:
        if purl := _PYPI_PURL.fullmatch(text):
            return _pypi_ref(purl, source, pypi)
        if (kind := _direct_kind(text)) is not None and not text.startswith("@"):
            return DirectReference(npm.id, kind, redact_url(text), source)
        name, version = _split_name(text)
        return _registry_ref(name, version, source, npm)
    except DomainError as exc:
        return ParseIssue(location, f"invalid package spec: {exc}")
