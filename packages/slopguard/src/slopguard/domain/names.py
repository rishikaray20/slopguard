"""Value objects for ecosystems and package names."""

import re
from dataclasses import dataclass
from urllib.parse import quote

from slopguard.domain.errors import DomainError, InvalidPackageNameError

MAX_NAME_LENGTH = 214
_ECOSYSTEM_ID = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
# Ecosystem-neutral safety net applied on top of each ecosystem's own rules: whatever an
# ecosystem accepts must still be safe in a URL path segment, a filename and a SQL parameter.
_SAFE_NAME = re.compile(r"^(?:@[A-Za-z0-9._-]+/)?[A-Za-z0-9._-]+$")


@dataclass(frozen=True, slots=True, order=True)
class EcosystemId:
    value: str

    def __post_init__(self) -> None:
        if not _ECOSYSTEM_ID.fullmatch(self.value):
            msg = f"invalid ecosystem id {self.value!r}"
            raise DomainError(msg)

    def __str__(self) -> str:
        return self.value


PYPI = EcosystemId("pypi")
NPM = EcosystemId("npm")


def _unsafe_reason(value: str) -> str | None:
    if not value:
        return "empty name"
    if len(value) > MAX_NAME_LENGTH:
        return f"longer than {MAX_NAME_LENGTH} characters"
    if not _SAFE_NAME.fullmatch(value):
        return "contains characters outside [A-Za-z0-9._-@/]"
    parts = value.removeprefix("@").split("/")
    if any(part in {".", ".."} or part.startswith(".") for part in parts):
        return "path-like component"
    return None


@dataclass(frozen=True, slots=True, order=True)
class PackageName:
    """A validated, normalised package name in one ecosystem.

    Build instances through :meth:`slopguard.domain.ecosystem.Ecosystem.name`, which applies
    the ecosystem's rules first. The constructor enforces only the ecosystem-neutral rules
    that keep a name safe to place in a URL, path or query.
    """

    ecosystem: EcosystemId
    value: str

    def __post_init__(self) -> None:
        reason = _unsafe_reason(self.value)
        if reason is not None:
            msg = f"unsafe package name ({reason})"
            raise InvalidPackageNameError(msg)

    @property
    def is_scoped(self) -> bool:
        return self.value.startswith("@")

    def url_component(self) -> str:
        """Percent-encode for a single URL path segment (``@scope/x`` -> ``@scope%2Fx``)."""
        return quote(self.value, safe="@")

    def __str__(self) -> str:
        return f"{self.ecosystem}:{self.value}"
