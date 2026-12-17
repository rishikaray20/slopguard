"""npm package specs, read the way npm-package-arg 13 reads them (docs/verification/resolvers.md).

Deny by default: a spec names a registry package only if its version part is a semver range or
a plain dist-tag. Whatever npm-package-arg would send to git, a URL, a tarball or a folder is a
``DirectReference`` (``evil.example:u/r`` and ``git@host:u/r`` are git, ``x.tar`` and
``C:/x`` are local), and anything else is an UNCHECKED issue. Aliases
``alias@npm:real@range`` name the *real* package, which is what gets installed. pnpm accepts
``pypi:name`` and ``pkg:pypi/name`` purls, which are routed to the PyPI ecosystem.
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

# npa.js: isURL, isGit (on the whole argument), isFileType, isWindowsFile (a superset of
# isPosixFile, so a path is a path on every platform) and hasSlashes on Windows.
_IS_URL = re.compile(r"^(?:git[+])?[a-z]+:", re.IGNORECASE)
_IS_GIT = re.compile(r"^[^@]+@[^:.]+\.[^:]+:.+$", re.IGNORECASE)
_FILE_TYPE = re.compile(r"[.](?:tgz|tar\.gz|tar)$", re.IGNORECASE)
_FILE_START = re.compile(r"^(?:[.]|~[/]|[/\\]|[a-zA-Z]:)")
_SLASHES = re.compile(r"[/\\]")
_GITHUB_SHORTHAND = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:#.*)?$")
_PYPI_PURL = re.compile(r"^(?:pypi:|pkg:pypi/)(?P<name>[^@=<>!~ ]+)(?:[@=]=?(?P<spec>.+))?$")
_LOCAL_SCHEMES = ("file:", "link:", "portal:", "workspace:")
_GIT_SCHEMES = ("git:", "git+", "github:", "gitlab:", "bitbucket:", "gist:", "sourcehut:")
# A tag is what encodeURIComponent leaves unchanged (npa fromRegistry, invalidTagName).
_TAG = re.compile(r"[A-Za-z0-9\-_.!~*'()]+")
# node-semver ranges, loose mode: comparators of partial versions, hyphen ranges, ``||``.
_XR = r"(?:\d+|[xX*])"
_IDS = r"[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*"
_PARTIAL = rf"[v=]*{_XR}(?:\.{_XR}(?:\.{_XR}(?:-?{_IDS})?(?:\+{_IDS})?)?)?"
_COMPARATOR = re.compile(rf"(?:[<>]=?|=|~>?|\^)?{_PARTIAL}")
_HYPHEN = re.compile(rf"({_PARTIAL})\s+-\s+({_PARTIAL})")
_OPERATOR_SPACE = re.compile(r"([<>]=?|=|~>?|\^)\s+")
MAX_SPEC_LENGTH = 2048
UNREADABLE = "npm would not read this as a version range or tag"


def _split_name(spec: str) -> tuple[str, str | None]:
    at = spec.find("@", 1)
    return (spec, None) if at < 0 else (spec[:at], spec[at + 1 :] or None)


def _is_range_set(text: str) -> bool:
    if not text or _HYPHEN.fullmatch(text):
        return True
    tokens = _OPERATOR_SPACE.sub(r"\1", text).split()
    return all(_COMPARATOR.fullmatch(token) for token in tokens)


def is_registry_version(text: str) -> bool:
    """Tell whether npm reads ``text`` as a semver range or a dist-tag (deny by default)."""
    text = text.strip()
    if _TAG.fullmatch(text):
        return True
    return all(_is_range_set(part.strip()) for part in text.split("||"))


def _scheme_kind(lowered: str) -> DirectKind:
    if lowered.startswith(_LOCAL_SCHEMES):
        return DirectKind.PATH
    if lowered.startswith(_GIT_SCHEMES):
        return DirectKind.VCS
    return DirectKind.URL  # http(s) tarballs; npm refuses any other scheme


def spec_kind(spec: str) -> DirectKind | None:
    """Return the direct kind of a version part (npa ``resolve`` order), None for the registry."""
    lowered = spec.lower()
    if lowered.startswith(_LOCAL_SCHEMES) or _FILE_START.match(spec):
        return DirectKind.PATH
    if _IS_URL.match(spec):
        return _scheme_kind(lowered)
    if _IS_GIT.match(spec) or _GITHUB_SHORTHAND.fullmatch(spec):
        return DirectKind.VCS
    if _SLASHES.search(spec) or _FILE_TYPE.search(spec):
        return DirectKind.PATH
    return None


def _whole_kind(text: str) -> DirectKind | None:
    """Apply npa's checks on the whole argument, before it is split at the version ``@``."""
    if _IS_URL.match(text) and not text.lower().startswith("npm:"):
        return _scheme_kind(text.lower())
    if _IS_GIT.match(text):
        return DirectKind.VCS
    name = _split_name(text)[0]
    if not name.startswith("@") and (_SLASHES.search(name) or _FILE_TYPE.search(name)):
        return spec_kind(text) or DirectKind.PATH
    return None


class _Reader:
    """Turns one spec into a requirement for ``source``, or an issue at ``location``."""

    def __init__(self, npm: Ecosystem, source: Source, location: str) -> None:
        self._npm = npm
        self._source = source
        self._location = location

    def read(self, text: str) -> Requirement | ParseIssue:
        if (kind := _whole_kind(text)) is not None:
            return DirectReference(self._npm.id, kind, redact_url(text), self._source)
        if text.lower().startswith("npm:"):
            return self._alias(text[4:])
        name, version = _split_name(text)
        if version is None and not self._npm.is_valid(name):
            kind = spec_kind(name)
            return self._direct(kind, name, None) if kind else self.issue("invalid package name")
        return self._version(name, version)

    def _version(self, name: str, version: str | None) -> Requirement | ParseIssue:
        if version is None:
            return PackageRef(self._npm.name(name), None, self._source)
        if version.lower().startswith("npm:"):  # npa: after file specs, which "npm:" is not
            return self._alias(version[4:])
        if (kind := spec_kind(version)) is not None:
            return self._direct(kind, version, name)
        if not is_registry_version(version):
            return self.issue(UNREADABLE)
        return PackageRef(self._npm.name(name), VersionSpec(version), self._source)

    def _alias(self, real: str) -> Requirement | ParseIssue:
        """Read an alias target as npa fromAlias does: a named registry package, not an alias."""
        target = None if real.lower().startswith("npm:") else self.read(real)
        if not isinstance(target, PackageRef):
            return self.issue("an npm: alias must name a registry package")
        return target

    def _direct(self, kind: DirectKind, target: str, name: str | None) -> DirectReference:
        named = self._npm.name(name) if name is not None else None
        return DirectReference(self._npm.id, kind, redact_url(target), self._source, named)

    def issue(self, message: str) -> ParseIssue:
        return ParseIssue(self._location, message)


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
        return _Reader(npm, source, location).read(text)
    except DomainError as exc:
        return ParseIssue(location, f"invalid package spec: {exc}")
