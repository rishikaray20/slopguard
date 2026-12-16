"""Parsing ports: manifests, lockfiles and install commands."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from slopguard.domain.names import EcosystemId
from slopguard.domain.package import Requirement


@dataclass(frozen=True, slots=True)
class ParseIssue:
    """Something in the input that was skipped; reported, never fatal."""

    location: str
    message: str


@dataclass(frozen=True, slots=True)
class ParsedRequirements:
    requirements: tuple[Requirement, ...]
    issues: tuple[ParseIssue, ...] = field(default=())

    @classmethod
    def of(cls, items: Iterable[Requirement | ParseIssue]) -> "ParsedRequirements":
        materialised = list(items)
        return cls(
            tuple(i for i in materialised if not isinstance(i, ParseIssue)),
            tuple(i for i in materialised if isinstance(i, ParseIssue)),
        )


class ManifestParser(Protocol):
    """Parses one manifest or lockfile format."""

    @property
    def ecosystem(self) -> EcosystemId: ...

    def handles(self, filename: str) -> bool: ...

    def parse(self, filename: str, text: str) -> ParsedRequirements: ...


@dataclass(frozen=True, slots=True)
class InstallRequest:
    """An install command understood as data: which tool, what it would install.

    ``reads_manifest`` is set for bare ``npm install`` / ``pip install -r`` style requests
    whose packages come from files rather than argv.
    """

    tool: str
    ecosystem: EcosystemId
    requirements: tuple[Requirement, ...]
    manifest_files: tuple[str, ...] = field(default=())
    issues: tuple[ParseIssue, ...] = field(default=())

    @property
    def reads_manifest(self) -> bool:
        return bool(self.manifest_files)


class InstallCommandParser(Protocol):
    def parse(self, argv: Sequence[str]) -> InstallRequest | None:
        """Return the request, or ``None`` when argv is not an install command."""
        ...
