"""Helpers shared by the resolver adapters (no tool-specific knowledge here)."""

import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.errors import DomainError
from slopguard.domain.names import EcosystemId
from slopguard.domain.package import (
    DirectKind,
    DirectReference,
    PackageRef,
    Requirement,
    Source,
    VersionSpec,
)
from slopguard.domain.text import sanitize_line
from slopguard.ports.parsing import InstallRequest, IssueKind, ParseIssue
from slopguard.ports.resolving import (
    ProcessResult,
    Resolution,
    ResolutionStatus,
    ResolvedPackage,
    Unresolved,
)

# Failures that mean "no network", not "no such package" (pip, npm, uv wording).
_NETWORK = re.compile(
    r"NewConnectionError|Could not fetch URL|ProxyError|SSLError|Temporary failure in name "
    r"resolution|getaddrinfo|ENOTFOUND|EAI_AGAIN|ECONNREFUSED|ETIMEDOUT|ECONNRESET|"
    r"dns error|error sending request|Failed to fetch|ENOTCACHED|offline mode",
    re.IGNORECASE,
)
NEEDS_BUILD = "cannot be resolved without running package code (no wheel, or no such package)"
DIRECT = "direct reference (URL, VCS or path): resolving it could build or run its code"
MAX_ATTEMPTS = 4  # one run, then a retry each time the tool names requirements it cannot find


def skipped(tool: str, notice: str, issues: Iterable[ParseIssue] = ()) -> Resolution:
    return Resolution(ResolutionStatus.SKIPPED, tool, issues=tuple(issues), notice=notice)


def network_down(stderr: str) -> bool:
    return _NETWORK.search(stderr) is not None


def origin(url: str) -> str:
    """Return the host of a download URL, never the path or query (they may be signed)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    return (parts.hostname or "") if parts.scheme in {"http", "https"} else parts.scheme


def source_issue(message: str) -> ParseIssue:
    return ParseIssue("resolver", sanitize_line(message, 200), IssueKind.SOURCE)


def first_error(stderr: str) -> str:
    """Return the first line that looks like an error, cleaned for display."""
    lines = [line for line in stderr.splitlines() if line.strip()]
    errors = [line for line in lines if "error" in line.lower()]
    return sanitize_line((errors or lines or ["no output"])[0], 160)


def project(ecosystem: EcosystemId) -> DirectReference:
    """Stand for the project itself, when no named requirement explains a failure."""
    return DirectReference(ecosystem, DirectKind.PATH, ".", Source.MANIFEST)


def unresolved_all(
    tool: str,
    ecosystem: EcosystemId,
    refs: Sequence[Requirement],
    reason: str,
    done: Sequence[Unresolved] = (),
) -> Resolution:
    """Fail closed: every remaining requirement (or the project, if none) is unresolved."""
    rest = tuple(Unresolved(r, reason) for r in (refs or [project(ecosystem)]))
    return Resolution(ResolutionStatus.RESOLVED, tool, unresolved=(*done, *rest))


def package(
    ecosystem: Ecosystem, name: object, version: object, url: object = ""
) -> ResolvedPackage | None:
    """Build a resolved package from (untrusted) tool output; None when any part is unusable."""
    if not isinstance(name, str) or not isinstance(version, str) or not ecosystem.is_valid(name):
        return None
    try:
        ref = PackageRef(ecosystem.name(name), VersionSpec(version), Source.RESOLVER)
    except DomainError:
        return None
    return ResolvedPackage(ref, origin(url) if isinstance(url, str) else "")


class Step(Protocol):
    """One tool's resolve command, as the shared retry loop drives it."""

    @property
    def tool(self) -> str: ...

    @property
    def ecosystem(self) -> EcosystemId: ...

    @property
    def without_names(self) -> bool:
        """Whether the tool runs on the project alone (npm); pip and uv need names."""
        ...

    def run(self, refs: Sequence[PackageRef]) -> ProcessResult: ...

    def offline(self, result: ProcessResult) -> bool: ...

    def missing(self, result: ProcessResult, refs: Sequence[PackageRef]) -> list[PackageRef]: ...

    def read(
        self, result: ProcessResult, refs: Sequence[PackageRef], done: Sequence[Unresolved]
    ) -> Resolution: ...


def attempts(step: Step, refs: Sequence[PackageRef], done: Sequence[Unresolved]) -> Resolution:
    """Resolve; drop the names the tool cannot find and retry; fail closed on anything else."""
    for _ in range(MAX_ATTEMPTS):
        if not refs and not step.without_names:
            return Resolution(ResolutionStatus.RESOLVED, step.tool, unresolved=tuple(done))
        outcome = _attempt(step, refs, done)
        if isinstance(outcome, Resolution):
            return outcome
        done = [*done, *(Unresolved(r, NEEDS_BUILD) for r in outcome)]
        refs = [r for r in refs if r not in outcome]
    reason = f"{step.tool}: too many unresolvable requirements"
    return unresolved_all(step.tool, step.ecosystem, refs, reason, done)


def _attempt(
    step: Step, refs: Sequence[PackageRef], done: Sequence[Unresolved]
) -> Resolution | list[PackageRef]:
    result = step.run(refs)
    if result.timed_out or step.offline(result):
        return skipped(
            step.tool, f"{step.tool} could not reach the registry ({first_error(result.stderr)})"
        )
    if result.returncode == 0 and not result.truncated:
        return step.read(result, refs, done)
    missing = step.missing(result, refs)
    reason = f"{step.tool}: {first_error(result.stderr)}"
    return missing or unresolved_all(step.tool, step.ecosystem, refs, reason, done)


def split(
    requirements: Iterable[Requirement], ecosystem: EcosystemId
) -> tuple[list[PackageRef], list[Unresolved]]:
    """Registry names to resolve, and direct references, which are never resolved."""
    own = [r for r in requirements if r.ecosystem == ecosystem]
    refs = [r for r in own if isinstance(r, PackageRef)]
    return refs, [Unresolved(r, DIRECT) for r in own if isinstance(r, DirectReference)]


def every[T](items: Iterable[T | None]) -> tuple[T, ...] | None:
    """All the items, or None when any is missing (one unreadable entry voids the output)."""
    found = tuple(items)
    return None if any(i is None for i in found) else tuple(i for i in found if i is not None)


def foreign(
    tool: str, packages: Iterable[ResolvedPackage], public: frozenset[str]
) -> tuple[ParseIssue, ...]:
    """Report each download host other than the public registry's as a source finding."""
    hosts = sorted({p.origin for p in packages if p.origin not in public})
    return tuple(source_issue(f"{tool} would download from {host}") for host in hosts)


def python_spec(ref: PackageRef) -> str:
    """Return the requirement as written, ``name[extras]spec; marker``, as pip and uv read it."""
    extras = f"[{','.join(ref.extras)}]" if ref.extras else ""
    marker = f"; {ref.marker}" if ref.marker else ""
    return ref.name.value + extras + (ref.spec.text if ref.spec else "") + marker


def python_specs(refs: Iterable[PackageRef]) -> list[str]:
    """Each distinct requirement once; specs that conflict are all kept (the tool then fails)."""
    return list(dict.fromkeys(map(python_spec, refs)))


def forwarded(request: InstallRequest, constraint_option: str) -> tuple[str, ...]:
    """Return the request's resolution options and absolute constraint files, for a resolve.

    Constraint files are passed only after the fast parse found no option line in them.
    """
    files = (f"{constraint_option}={Path(f).absolute()}" for f in request.constraint_files)
    return (*request.resolver_options, *files)
