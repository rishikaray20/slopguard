"""Resolver mode: ask the real package manager what an install would fetch (ADR 0008).

A resolver runs the tool in a mode that resolves the full dependency set without running
package code (pip ``--dry-run --report`` with wheels only, npm ``--package-lock-only
--ignore-scripts`` in a throwaway copy, uv ``pip compile --no-build``). Whatever it cannot settle
that way is reported as unresolved, never silently dropped.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from slopguard.domain.package import PackageRef, Requirement
from slopguard.ports.parsing import InstallRequest, ParseIssue


class ResolutionStatus(StrEnum):
    RESOLVED = "resolved"  # the tool resolved everything it was given (some items may be
    # unresolved, listed separately)
    SKIPPED = "skipped"  # no resolution: tool, network or support missing, or a custom source


@dataclass(frozen=True, slots=True)
class ResolvedPackage:
    ref: PackageRef  # name and the exact version the tool chose
    origin: str = ""  # host that would serve it, when the tool says (never a full URL)


@dataclass(frozen=True, slots=True)
class Unresolved:
    requirement: Requirement
    reason: str


@dataclass(frozen=True, slots=True)
class Resolution:
    status: ResolutionStatus
    tool: str
    packages: tuple[ResolvedPackage, ...] = ()
    unresolved: tuple[Unresolved, ...] = ()
    issues: tuple[ParseIssue, ...] = ()  # e.g. a non-default index in the tool's config
    notice: str = ""  # why resolution was skipped; shown to the user


class DependencyResolver(Protocol):
    """Resolves one tool's install request; never raises for tool or network failures."""

    @property
    def tools(self) -> frozenset[str]: ...

    def resolve(self, request: InstallRequest, requirements: Sequence[Requirement]) -> Resolution:
        """Resolve ``requirements`` (everything the install names) the way the tool would."""
        ...


@dataclass(frozen=True, slots=True)
class ProcessResult:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    truncated: bool = False  # output exceeded the cap; treat as a failure


class ProcessRunner(Protocol):
    """Runs a program from an argv list (never a shell) with a timeout and an output cap."""

    def which(self, program: str) -> str | None:
        """Return the absolute path of ``program`` on PATH, or None."""
        ...

    def run(
        self,
        argv: Sequence[str],
        cwd: Path,
        stdin: str = "",
        env: Mapping[str, str] | None = None,
    ) -> ProcessResult:
        """Run ``argv`` (argv[0] an absolute path from ``which``) and capture its output."""
        ...
