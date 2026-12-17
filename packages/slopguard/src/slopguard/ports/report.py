"""The check report: the contract between the check use case and its presenters."""

from dataclasses import dataclass, field
from enum import IntEnum, StrEnum

from slopguard.domain.package import PackageRef, Requirement
from slopguard.domain.registry import RegistrySnapshot
from slopguard.domain.risk import Decision
from slopguard.ports.parsing import ParseIssue


class ExitCode(IntEnum):
    """Documented exit codes (README, ``slopguard --help``)."""

    ALLOW = 0  # nothing blocked (and, with --strict, nothing warned)
    BLOCK = 1  # at least one package blocked
    WARN = 2  # with --strict only: nothing blocked, at least one warning
    ERROR = 3  # bad arguments, unreadable input, invalid policy or an internal failure


class FindingKind(StrEnum):
    """Stable categories; each maps to one SARIF rule."""

    NOT_FOUND = "not-found"
    MALICIOUS = "known-malicious"
    UNVERIFIED = "unverified"  # the registry could not be reached
    RISK = "risky-metadata"
    DIRECT = "direct-reference"
    UNRESOLVED = "unresolved"  # resolver mode could not settle it without running package code
    OK = "ok"


@dataclass(frozen=True, slots=True)
class Location:
    path: str
    line: int = 1


@dataclass(frozen=True, slots=True)
class Finding:
    requirement: Requirement
    decision: Decision
    reasons: tuple[str, ...]
    locations: tuple[Location, ...]
    kind: FindingKind
    score: float = 0.0

    @property
    def name(self) -> str:
        requirement = self.requirement
        if isinstance(requirement, PackageRef):
            return requirement.name.value
        return requirement.name.value if requirement.name else requirement.target


@dataclass(frozen=True, slots=True)
class CheckReport:
    findings: tuple[Finding, ...]
    issues: tuple[ParseIssue, ...] = ()
    unchanged: int = 0  # names skipped in diff mode because the base already had them
    files: tuple[str, ...] = field(default=())
    snapshots: tuple[RegistrySnapshot, ...] = ()  # provenance of the local name snapshots

    def count(self, decision: Decision) -> int:
        return sum(1 for f in self.findings if f.decision is decision)

    def exit_code(self, *, strict: bool = False) -> ExitCode:
        worst = Decision.strictest(f.decision for f in self.findings)
        if worst is Decision.BLOCK:
            return ExitCode.BLOCK
        return ExitCode.WARN if strict and worst is Decision.WARN else ExitCode.ALLOW
