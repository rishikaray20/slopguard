"""Resolver mode for the install wrappers (ADR 0008 amendment 2).

After the fast parse allows a command, the real package manager is asked what it would install;
every name it reports is checked like a named one. Resolution is skipped, with a notice, when
no resolver serves the tool, when a non-default package source is in effect (its packages
could carry dependencies the tool would build), or when the tool or the network is missing.
A skipped resolution still leaves every direct reference unresolved, as a resolver would
(bypass review round 1, re-check): only ``--parse-only`` reports them as mere warnings. Under
``--strict`` a skip the user did not ask for is unchecked, so the install stops (round 2).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from slopguard.domain.names import PackageName
from slopguard.domain.package import DirectReference, PackageRef, Requirement, Source
from slopguard.ports.parsing import InstallRequest, IssueKind, ParseIssue
from slopguard.ports.report import Location
from slopguard.ports.resolving import DependencyResolver, Resolution, ResolutionStatus, Unresolved

SOURCE_NOTICE = "a package source other than the public default is in effect"
DIRECT_UNRESOLVED = "direct reference (URL, VCS or path): resolution was skipped, so not checked"
STRICT_SKIP = "resolver mode was skipped, so the dependencies were not checked (--strict)"


@dataclass(frozen=True, slots=True)
class ResolvedInstall:
    """What to check after resolution: named and resolved requirements, and what was left."""

    requirements: Mapping[Requirement, Sequence[Location]]
    transitive: frozenset[PackageName] = frozenset()
    unresolved: tuple[Unresolved, ...] = ()
    issues: tuple[ParseIssue, ...] = ()
    notice: str = ""  # non-empty when resolution was skipped (parse-only)
    resolved: tuple[str, ...] = field(default=())  # names the tool chose, for the summary


class InstallResolution:
    """Picks the resolver for a tool and merges its answer into the checked requirements."""

    def __init__(self, resolvers: Sequence[DependencyResolver]) -> None:
        self._resolvers = {tool: r for r in resolvers for tool in r.tools}

    def resolve(
        self,
        request: InstallRequest,
        requirements: Mapping[Requirement, Sequence[Location]],
        issues: Sequence[ParseIssue],
        wanted: Sequence[Requirement] | None = None,
    ) -> ResolvedInstall:
        """Resolve ``wanted`` (the requirements as written: pins, extras, markers).

        ``requirements`` are the same, merged by package for assessment; they stand in for
        ``wanted`` when it is not given. Conflicting specs make the tool fail, which leaves
        them unresolved (fail closed).
        """
        resolver = self._resolvers.get(request.tool)
        if resolver is None:
            return skipped(requirements, f"no resolver for {request.tool} yet")
        if any(i.kind is IssueKind.SOURCE for i in issues):
            return skipped(requirements, SOURCE_NOTICE)
        asked = list(requirements) if wanted is None else list(wanted)
        return merge(requirements, resolver.resolve(request, asked))


def skipped(
    requirements: Mapping[Requirement, Sequence[Location]],
    notice: str,
    issues: Sequence[ParseIssue] = (),
) -> ResolvedInstall:
    """Resolution did not run: direct references stay unresolved (``on_unresolved`` decides)."""
    direct = (Unresolved(r, DIRECT_UNRESOLVED) for r in requirements)
    unresolved = tuple(u for u in direct if isinstance(u.requirement, DirectReference))
    return ResolvedInstall(requirements, unresolved=unresolved, issues=tuple(issues), notice=notice)


def merge(
    requirements: Mapping[Requirement, Sequence[Location]], resolution: Resolution
) -> ResolvedInstall:
    """Add the packages the resolver chose; those nobody named are dependencies (transitive)."""
    if resolution.status is ResolutionStatus.SKIPPED:
        return skipped(requirements, resolution.notice, resolution.issues)
    named = {r.name for r in requirements if r.name is not None}
    transitive = {p.ref.name for p in resolution.packages} - named
    where = [Location(f"dependency (resolved by {resolution.tool})")]
    merged: dict[Requirement, Sequence[Location]] = {
        **requirements,
        **{PackageRef(name, None, Source.RESOLVER): where for name in sorted(transitive, key=str)},
    }
    chosen = tuple(sorted({f"{p.ref.name.value} {p.ref.spec or ''}" for p in resolution.packages}))
    return ResolvedInstall(
        merged, frozenset(transitive), resolution.unresolved, resolution.issues, "", chosen
    )


def strict(resolved: ResolvedInstall, issues: Sequence[ParseIssue]) -> ResolvedInstall:
    """Under ``--strict`` a skipped resolution is unchecked, so the install stops (R2-r2-1).

    A package source already blocks under ``--strict`` (it is why resolution was skipped), so it
    adds nothing. ``--offline`` and ``--parse-only`` never get here: the user chose those.
    """
    sources = any(i.kind is IssueKind.SOURCE for i in (*issues, *resolved.issues))
    if not resolved.notice or sources:
        return resolved
    unchecked = ParseIssue("resolver", STRICT_SKIP, IssueKind.UNCHECKED)
    return replace(resolved, issues=(*resolved.issues, unchecked))
