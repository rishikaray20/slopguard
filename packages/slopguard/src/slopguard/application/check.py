"""The check use case behind ``slopguard check`` and the install wrappers.

Requirements are collected from manifest files (or an install command), optionally reduced to
names that are new compared with a git base (diff mode), assessed by the guard and turned into a
report. Direct references (URLs, VCS, paths) bypass the registry, so they cannot be checked:
they are reported as warnings.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from slopguard.application.signals import EXISTENCE, KNOWN_MALICIOUS
from slopguard.domain.names import PackageName
from slopguard.domain.package import DirectReference, PackageRef, Requirement
from slopguard.domain.policy import ResolverModes
from slopguard.domain.registry import RegistrySnapshot
from slopguard.domain.risk import Decision, SignalStatus
from slopguard.ports.guard import Assessment, PackageAssessor
from slopguard.ports.parsing import ManifestParser, ParseIssue
from slopguard.ports.registry import SnapshotCatalog
from slopguard.ports.report import CheckReport, Finding, FindingKind, Location
from slopguard.ports.resolving import Unresolved

ALLOW_LISTED_REASON = "allow-listed by policy"
DIRECT_REFERENCE_REASON = "direct reference (URL, VCS or path): not checked against a registry"
TRANSITIVE_CAP_REASON = "a dependency nobody named; policy resolver.on_transitive caps it at {}"


def kind_of(assessment: Assessment) -> FindingKind:
    for result in assessment.results:
        if result.forced is None:
            continue
        if result.signal == KNOWN_MALICIOUS:
            return FindingKind.MALICIOUS
        if result.signal == EXISTENCE:
            unknown = result.status is SignalStatus.UNAVAILABLE
            return FindingKind.UNVERIFIED if unknown else FindingKind.NOT_FOUND
    return FindingKind.OK if assessment.decision is Decision.ALLOW else FindingKind.RISK


def line_of(text: str, needle: str) -> int:
    """Return the 1-based line where ``needle`` first appears (case-insensitive), else 1."""
    lowered = needle.lower()
    for number, line in enumerate(text.splitlines(), start=1):
        if lowered in line.lower():
            return number
    return 1


@dataclass
class Collected:
    """Requirements merged by package for assessment, and every one as written for a resolver."""

    by_requirement: dict[Requirement, list[Location]] = field(default_factory=dict)
    issues: list[ParseIssue] = field(default_factory=list)
    originals: list[Requirement] = field(default_factory=list)

    def add(self, requirement: Requirement, location: Location) -> None:
        self.by_requirement.setdefault(key_of(requirement), []).append(location)
        self.originals.append(requirement)

    def read(self, path: str, text: str, parser: ManifestParser) -> None:
        parsed = parser.parse(path, text)
        self.issues.extend(parsed.issues)
        for requirement in parsed.requirements:
            needle = requirement.name.value if requirement.name else path
            self.add(requirement, Location(path, line_of(text, needle)))

    @property
    def wanted(self) -> tuple[Requirement, ...]:
        """Every requirement with its spec, extras and marker, duplicates dropped (in order)."""
        return tuple(dict.fromkeys(self.originals))


def key_of(requirement: Requirement) -> Requirement:
    """Merge the same package requested in several files (specs and sources may differ)."""
    if isinstance(requirement, PackageRef):
        return PackageRef(requirement.name, None, requirement.source)
    return requirement


def collect(
    files: Mapping[str, str], parsers: Sequence[ManifestParser], into: Collected | None = None
) -> Collected:
    """Read each file with the parser its name calls for."""
    collected = Collected() if into is None else into
    for path, text in files.items():
        parser = next((p for p in parsers if p.handles(path)), None)
        if parser is None:
            collected.issues.append(ParseIssue(path, "not a recognised manifest or lockfile"))
        else:
            collected.read(path, text, parser)
    return collected


def collect_as(files: Mapping[str, str], parser: ManifestParser, into: Collected) -> Collected:
    """Read every file with ``parser`` whatever its name (pip reads any ``-r`` file that way)."""
    for path, text in files.items():
        into.read(path, text, parser)
    return into


@dataclass(frozen=True, slots=True)
class Resolved:
    """Resolver-mode input to a check: which names only the resolver found, and what it left."""

    transitive: frozenset[PackageName] = frozenset()
    unresolved: tuple[Unresolved, ...] = ()


class CheckService:
    def __init__(
        self,
        assessor: PackageAssessor,
        modes: ResolverModes | None = None,
        catalog: SnapshotCatalog | None = None,
    ) -> None:
        self._assessor = assessor
        self._modes = modes or ResolverModes()
        self._catalog = catalog

    async def check(
        self,
        requirements: Mapping[Requirement, Sequence[Location]],
        issues: Iterable[ParseIssue] = (),
        baseline: frozenset[PackageName] | None = None,
        files: tuple[str, ...] = (),
        resolved: Resolved | None = None,
    ) -> CheckReport:
        fresh = _fresh(requirements, baseline)
        refs = [r for r in fresh if isinstance(r, PackageRef)]
        assessed = {a.ref.name: a for a in await self._assessor.assess(refs)}
        findings = [self._finding(r, tuple(locs), assessed) for r, locs in fresh.items()]
        if resolved is not None:
            findings = self._apply(findings, resolved, requirements)
        findings.sort(key=lambda f: (-f.decision.severity, f.name))
        unchanged = len(requirements) - len(fresh)
        return CheckReport(tuple(findings), tuple(issues), unchanged, files, self._snapshots())

    def _snapshots(self) -> tuple[RegistrySnapshot, ...]:
        """Provenance of the local name snapshots, reported with every check."""
        return tuple(self._catalog.snapshots()) if self._catalog else ()

    def _apply(
        self,
        findings: list[Finding],
        resolved: Resolved,
        requirements: Mapping[Requirement, Sequence[Location]],
    ) -> list[Finding]:
        """Cap dependencies' decisions by policy and add the unresolved requirements."""
        cap = self._modes.on_transitive
        capped = [
            _capped(f, cap) if f.requirement.name in resolved.transitive else f for f in findings
        ]
        decision = self._modes.on_unresolved
        unresolved = [
            Finding(
                u.requirement,
                decision,
                (u.reason,),
                tuple(requirements.get(key_of(u.requirement), (Location("resolver"),))),
                FindingKind.UNRESOLVED,
            )
            for u in resolved.unresolved
        ]
        return [*capped, *unresolved]

    @staticmethod
    def _finding(
        requirement: Requirement,
        locations: tuple[Location, ...],
        assessed: Mapping[PackageName, Assessment],
    ) -> Finding:
        if isinstance(requirement, DirectReference):
            direct = (DIRECT_REFERENCE_REASON,)
            return Finding(requirement, Decision.WARN, direct, locations, FindingKind.DIRECT)
        assessment = assessed[requirement.name]
        reasons = assessment.reasons or (
            (ALLOW_LISTED_REASON,) if assessment.allow_listed else ("no risk signals",)
        )
        kind = kind_of(assessment)
        return Finding(
            requirement, assessment.decision, reasons, locations, kind, assessment.score.value
        )


def _capped(finding: Finding, cap: Decision) -> Finding:
    if finding.decision.severity <= cap.severity:
        return finding
    reasons = (*finding.reasons, TRANSITIVE_CAP_REASON.format(cap.value))
    return Finding(
        finding.requirement, cap, reasons, finding.locations, finding.kind, finding.score
    )


def _fresh(
    requirements: Mapping[Requirement, Sequence[Location]], baseline: frozenset[PackageName] | None
) -> dict[Requirement, Sequence[Location]]:
    """Return the requirements to check: all, or in diff mode those the base did not have."""
    if baseline is None:
        return dict(requirements)
    return {r: locs for r, locs in requirements.items() if r.name is None or r.name not in baseline}
