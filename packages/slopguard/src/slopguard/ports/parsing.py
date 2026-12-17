"""Parsing ports: manifests, lockfiles and install commands."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from slopguard.domain.names import EcosystemId
from slopguard.domain.package import Requirement


class IssueKind(StrEnum):
    """Why part of an input could not simply be checked (decides refuse, warn or resolve)."""

    UNCHECKED = "unchecked"  # the fast parse could not check it; a resolver may
    UNKNOWN_OPTION = "unknown-option"  # not in the option table (refused unless allowed)
    FORBIDDEN_OPTION = "forbidden-option"  # never passed through
    SOURCE = "source"  # a package index or registry other than the public default


@dataclass(frozen=True, slots=True)
class ParseIssue:
    """Something in the input that was skipped; reported, never fatal."""

    location: str
    message: str
    kind: IssueKind = IssueKind.UNCHECKED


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

    ``manifest_files`` lists the files a ``pip install -r`` style request names explicitly:
    each must be readable, or the request cannot be checked. Those also in
    ``requirement_files`` are read as pip requirements files whatever their name (pip reads
    every ``-r`` file that way); the others by their name. ``optional_manifests`` are read
    only if present (``package.json`` and the lockfile for a bare ``npm install``).
    ``constraint_files`` (``-c``) and ``build_constraint_files`` add no names but are read for
    options they may carry; constraint files and ``resolver_options`` (``--pre``,
    ``--python-version``...) also change what the tool resolves, so resolver mode passes them on.
    ``program`` is the words that start the tool as the user typed them (``pip3``,
    ``python -m pip``; empty means the tool's name), so resolver mode runs the same program.
    ``follows_installed`` says whether the tool keeps an installed distribution that satisfies a
    requirement and follows that distribution's own metadata (pip and ``uv pip install``, not
    ``uv add``, which resolves a lockfile); ``environment_options`` pick that environment
    (``uv pip install --python``, ``--system``, ``--target``...).
    """

    tool: str
    ecosystem: EcosystemId
    requirements: tuple[Requirement, ...]
    manifest_files: tuple[str, ...] = field(default=())
    issues: tuple[ParseIssue, ...] = field(default=())
    optional_manifests: tuple[str, ...] = field(default=())
    constraint_files: tuple[str, ...] = field(default=())
    requirement_files: tuple[str, ...] = field(default=())
    build_constraint_files: tuple[str, ...] = field(default=())
    resolver_options: tuple[str, ...] = field(default=())
    program: tuple[str, ...] = field(default=())
    follows_installed: bool = True
    environment_options: tuple[str, ...] = field(default=())


class InstallCommandParser(Protocol):
    def parse(self, argv: Sequence[str]) -> InstallRequest | None:
        """Return the request, or ``None`` when argv is not an install command."""
        ...
