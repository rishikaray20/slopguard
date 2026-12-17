"""Requirements: what a manifest, lockfile or install command asks for."""

import re
from dataclasses import dataclass
from enum import StrEnum

from slopguard.domain.errors import DomainError
from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.text import has_unsafe_characters

MAX_SPEC_LENGTH = 256
MAX_TARGET_LENGTH = 2048
_USERINFO = re.compile(r"^(?P<scheme>[A-Za-z][A-Za-z0-9+.-]*://)[^/@]*@")


class Source(StrEnum):
    """Where a requirement was observed. Kept separate because they differ in reliability."""

    INSTALL_COMMAND = "install-command"
    MANIFEST = "manifest"
    LOCKFILE = "lockfile"
    IMPORT_STATEMENT = "import-statement"
    RESOLVER = "resolver"  # chosen by the package manager's own resolver (resolver mode)


class DirectKind(StrEnum):
    URL = "url"
    VCS = "vcs"
    PATH = "path"


@dataclass(frozen=True, slots=True)
class VersionSpec:
    """An ecosystem-specific version constraint kept verbatim (semantic parsing is an adapter)."""

    text: str

    def __post_init__(self) -> None:
        if not self.text or len(self.text) > MAX_SPEC_LENGTH:
            msg = "version spec must be 1-256 characters"
            raise DomainError(msg)
        if has_unsafe_characters(self.text):
            msg = "version spec contains control or escape characters"
            raise DomainError(msg)

    def __str__(self) -> str:
        return self.text


@dataclass(frozen=True, slots=True, order=True)
class PackageRef:
    """A registry package requested by name.

    ``extras`` and ``marker`` keep the rest of a PEP 508 requirement as written, so a resolver
    can be asked for exactly what the install asked for (``name[extra]>=1; marker``).
    """

    name: PackageName
    spec: VersionSpec | None
    source: Source
    extras: tuple[str, ...] = ()
    marker: str | None = None

    def __post_init__(self) -> None:
        detail = [*self.extras, self.marker or ""]
        if any(len(part) > MAX_SPEC_LENGTH or has_unsafe_characters(part) for part in detail):
            msg = "extras and markers must be under 256 characters, without control characters"
            raise DomainError(msg)

    @property
    def ecosystem(self) -> EcosystemId:
        return self.name.ecosystem


def redact_url(url: str) -> str:
    """Remove credentials (``user:token@``) from a URL before it is stored or shown."""
    return _USERINFO.sub(r"\g<scheme>***@", url)


@dataclass(frozen=True, slots=True)
class DirectReference:
    """A requirement that bypasses the registry (URL, VCS, local path).

    These cannot be hallucinated registry names, so they get their own verdict; the target is
    stored redacted and must already be free of control characters.
    """

    ecosystem: EcosystemId
    kind: DirectKind
    target: str
    source: Source
    name: PackageName | None = None

    def __post_init__(self) -> None:
        if not self.target or len(self.target) > MAX_TARGET_LENGTH:
            msg = "direct reference target must be 1-2048 characters"
            raise DomainError(msg)
        if has_unsafe_characters(self.target):
            msg = "direct reference contains control or escape characters"
            raise DomainError(msg)
        if redact_url(self.target) != self.target:
            msg = "direct reference must be redacted before construction"
            raise DomainError(msg)


type Requirement = PackageRef | DirectReference
