"""Ecosystem strategies: each registry's naming rules and normalisation."""

import re
from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator

from slopguard.domain.errors import InvalidPackageNameError, UnknownEcosystemError
from slopguard.domain.names import MAX_NAME_LENGTH, NPM, PYPI, EcosystemId, PackageName


class Ecosystem(ABC):
    """Strategy for one package registry."""

    @property
    @abstractmethod
    def id(self) -> EcosystemId: ...

    @property
    @abstractmethod
    def osv_name(self) -> str:
        """Ecosystem string used by OSV (``PyPI``, ``npm``)."""

    @abstractmethod
    def violation(self, raw: str) -> str | None:
        """Return why ``raw`` breaks the naming rules, or ``None`` when it is valid."""

    @abstractmethod
    def normalise(self, raw: str) -> str:
        """Canonical form used for comparison, caching and lookups."""

    def name(self, raw: str) -> PackageName:
        reason = self.violation(raw)
        if reason is not None:
            msg = f"invalid {self.id} package name: {reason}"
            raise InvalidPackageNameError(msg)
        return PackageName(self.id, self.normalise(raw))

    def is_valid(self, raw: str) -> bool:
        return self.violation(raw) is None


def _length_violation(raw: str) -> str | None:
    if not raw:
        return "empty"
    if len(raw) > MAX_NAME_LENGTH:
        return f"longer than {MAX_NAME_LENGTH} characters"
    return None


class PyPIEcosystem(Ecosystem):
    """PEP 508 names, normalised per PEP 503."""

    _VALID = re.compile(r"^(?:[A-Za-z0-9]|[A-Za-z0-9][A-Za-z0-9._-]*[A-Za-z0-9])$")
    _SEPARATORS = re.compile(r"[-_.]+")

    @property
    def id(self) -> EcosystemId:
        return PYPI

    @property
    def osv_name(self) -> str:
        return "PyPI"

    def violation(self, raw: str) -> str | None:
        too_long_or_empty = _length_violation(raw)
        if too_long_or_empty is not None:
            return too_long_or_empty
        if not self._VALID.fullmatch(raw):
            return "must match PEP 508 name syntax"
        return None

    def normalise(self, raw: str) -> str:
        return self._SEPARATORS.sub("-", raw).lower()


class NpmEcosystem(Ecosystem):
    """npm names as accepted by the registry.

    Lookups are case-sensitive and legacy packages may contain capitals (``JSONStream``), so
    normalisation is the identity. New-package rules (lowercase only) are not enforced
    because the guard must recognise legacy names that really exist.
    """

    _PART = re.compile(r"^[A-Za-z0-9-][A-Za-z0-9._-]*$")
    _SCOPED = re.compile(r"^@([^/]+)/([^/]+)$")
    _RESERVED = frozenset({"node_modules", "favicon.ico"})

    @property
    def id(self) -> EcosystemId:
        return NPM

    @property
    def osv_name(self) -> str:
        return "npm"

    def violation(self, raw: str) -> str | None:
        too_long_or_empty = _length_violation(raw)
        if too_long_or_empty is not None:
            return too_long_or_empty
        if raw.lower() in self._RESERVED:
            return "reserved name"
        if raw.startswith("@"):
            return self._scoped_violation(raw)
        return None if self._PART.fullmatch(raw) else "invalid characters or leading . or _"

    def _scoped_violation(self, raw: str) -> str | None:
        match = self._SCOPED.fullmatch(raw)
        if match is None:
            return "scoped names must look like @scope/name"
        if all(self._PART.fullmatch(part) for part in match.groups()):
            return None
        return "invalid characters in scope or name"

    def normalise(self, raw: str) -> str:
        return raw


class EcosystemRegistry:
    """Explicit registry of ecosystem strategies (adding one never edits callers)."""

    def __init__(self, ecosystems: Iterable[Ecosystem]) -> None:
        self._by_id = {ecosystem.id: ecosystem for ecosystem in ecosystems}

    def get(self, ecosystem_id: EcosystemId) -> Ecosystem:
        try:
            return self._by_id[ecosystem_id]
        except KeyError:
            msg = f"no ecosystem registered for {ecosystem_id}"
            raise UnknownEcosystemError(msg) from None

    def by_text(self, text: str) -> Ecosystem:
        return self.get(EcosystemId(text))

    def __iter__(self) -> Iterator[Ecosystem]:
        return iter(self._by_id.values())


def builtin_ecosystems() -> tuple[Ecosystem, ...]:
    return (PyPIEcosystem(), NpmEcosystem())
