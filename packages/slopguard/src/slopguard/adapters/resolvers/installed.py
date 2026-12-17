"""The target environment, as the real command sees it (bypass review R2-r2-3).

pip and ``uv pip install`` keep an installed distribution that satisfies a requirement and
follow the Requires-Dist of its installed METADATA, not the registry's, while the resolvers
resolve from registry metadata only (pip ``--ignore-installed``, ``uv pip compile`` in an empty
directory). So after a resolve each resolver also asks about the environment the real command
installs into, with the same program and in the directory where that command runs, and adds
what the environment makes the tool fetch (resolvers.md, "Bypass review round 2"):

* uv: ``uv pip install --dry-run --no-build`` (uv.py); uv refuses a direct URL in a
  dependency's metadata, and ``--no-build`` stops any build.
* pip: ``pip install --dry-run`` without ``--ignore-installed`` would build a direct URL named
  in installed metadata (RS7), so pip is asked ``pip inspect`` instead (read-only, offline), and
  the installed requirements are walked here with pip's rules: markers evaluated for the
  environment pip reports, extras as asked, an installed distribution kept when its version
  satisfies the requirement. Installed packages reached that way are checked too; a requirement
  only a version the resolve did not choose satisfies, a direct URL, or extras on a package
  that is not kept, is unresolved. Anything unreadable makes everything unresolved.
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeGuard

from packaging.requirements import InvalidRequirement
from packaging.requirements import Requirement as Pep508
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

from slopguard.adapters.resolvers.common import first_error, package, unresolved_all
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.errors import DomainError
from slopguard.domain.package import PackageRef, Source
from slopguard.ports.parsing import InstallRequest
from slopguard.ports.resolving import (
    ProcessResult,
    ProcessRunner,
    Resolution,
    ResolutionStatus,
    ResolvedPackage,
    Unresolved,
)

INSPECT = ("inspect", "--disable-pip-version-check", "--no-input")
REPORT_VERSION = "1"
MAX_VISITS = 4096  # (package, extras) visits; more fails closed
BASE = ""  # the context of a distribution's own requirements, with no extra
URL_REASON = (
    "the installed {parent} requires it from a direct URL in its own metadata; pip would "
    "fetch it and might build it"
)
FETCH_REASON = (
    "the installed {parent} requires it in its own metadata, in a version or with extras the "
    "resolve did not choose; pip would fetch it unchecked"
)
UNREADABLE = "the installed {parent} has a requirement slopguard cannot read"


def program_argv(runner: ProcessRunner, request: InstallRequest) -> list[str] | None:
    """Return the program the real command runs, found as the wrapper finds it (``which``)."""
    words = request.program or (request.tool,)
    found = runner.which(words[0])
    if found is None:
        return None
    if Path(words[0]).name != words[0]:  # typed as a path: the resolver runs elsewhere
        found = str(Path(found).absolute())
    return [found, *words[1:]]


def combine(first: Resolution, second: Resolution) -> Resolution:
    """Both resolves of one install together; a skipped second one skips the whole."""
    if second.status is ResolutionStatus.SKIPPED:
        return second
    return Resolution(
        ResolutionStatus.RESOLVED,
        first.tool,
        tuple(dict.fromkeys((*first.packages, *second.packages))),
        tuple(dict.fromkeys((*first.unresolved, *second.unresolved))),
        tuple(dict.fromkeys((*first.issues, *second.issues))),
    )


def fail_closed(
    tool: str, ecosystem: Ecosystem, refs: Sequence[PackageRef], first: Resolution, reason: str
) -> Resolution:
    """Keep the first resolve; every requirement not already unresolved becomes unresolved."""
    done = {u.requirement for u in first.unresolved}
    rest = [r for r in refs if r not in done]
    return combine(first, unresolved_all(tool, ecosystem.id, rest, reason))


@dataclass(frozen=True, slots=True)
class Installed:
    version: str
    requires: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Environment:
    """What ``pip inspect`` reports: the installed distributions and the marker values."""

    installed: Mapping[str, Installed]
    markers: Mapping[str, str]


_SKIPPED = ("", Installed("", ()))


def read_inspect(stdout: str, ecosystem: Ecosystem) -> Environment | None:
    """Read a version-1 ``pip inspect`` report; None for anything else (fail closed)."""
    report = _report(stdout)
    if report is None:
        return None
    items, markers = report
    found = [_installed(item, ecosystem) for item in items]
    if None in found:
        return None
    # pip keeps the last of two distributions with one name, as this dict does
    entries = dict(f for f in found if f is not None and f is not _SKIPPED)
    return Environment(entries, markers)


def _report(stdout: str) -> tuple[list[object], dict[str, str]] | None:
    """Return the installed list and the marker values of the report, if it has both."""
    try:
        report = json.loads(stdout)
    except ValueError:
        return None
    if not isinstance(report, dict) or report.get("version") != REPORT_VERSION:
        return None
    items, markers = report.get("installed"), report.get("environment")
    if not isinstance(items, list) or not _strings(markers):
        return None
    return items, markers


def _strings(value: object) -> TypeGuard[dict[str, str]]:
    return isinstance(value, dict) and all(isinstance(v, str) for v in value.values())


def _installed(item: object, ecosystem: Ecosystem) -> tuple[str, Installed] | None:
    """One installed distribution; a name outside PEP 508 is skipped (no requirement names it)."""
    metadata = item.get("metadata") if isinstance(item, dict) else None
    if not isinstance(metadata, dict):
        return None
    name, version = metadata.get("name"), metadata.get("version")
    requires = metadata.get("requires_dist", [])
    if not isinstance(name, str) or not isinstance(version, str):
        return None  # pip would still find it, by its directory's name
    if not ecosystem.is_valid(name):
        return _SKIPPED
    if not isinstance(requires, list):
        return None
    if not all(isinstance(r, str) for r in requires):
        return None
    return ecosystem.normalise(name), Installed(version, tuple(requires))


def _satisfies(specifier: SpecifierSet, version: str) -> bool:
    """Whether pip keeps an installed version: its requirement's specifier contains it."""
    if not specifier:
        return True
    try:
        return specifier.contains(Version(version), prereleases=True)
    except InvalidVersion:
        return False


def _applies(requirement: Pep508, contexts: Iterable[str], markers: Mapping[str, str]) -> bool:
    """Whether pip follows the requirement for these contexts (the base, or an extra)."""
    wanted = set(contexts)
    if requirement.marker is None:
        return BASE in wanted
    for context in wanted:
        try:
            if requirement.marker.evaluate({**markers, "extra": context}):
                return True
        except ValueError:  # an undefined comparison or value: assume it applies
            return True
    return False


def _extras(names: Iterable[str]) -> frozenset[str]:
    return frozenset(canonicalize_name(n) for n in names)


@dataclass
class _Walk:
    """pip's view of the installed requirements reachable from the resolved packages."""

    environment: Environment
    chosen: Mapping[str, str]  # resolved name -> version
    ecosystem: Ecosystem
    visited: dict[str, set[str]] = field(default_factory=dict)
    queue: list[tuple[str, frozenset[str]]] = field(default_factory=list)
    kept: dict[str, str] = field(default_factory=dict)  # installed, not resolved: version
    fetched: dict[str, str] = field(default_factory=dict)  # name -> why it is unresolved

    def run(self, roots: Iterable[tuple[str, frozenset[str]]]) -> bool:
        self.queue.extend(roots)
        for _ in range(MAX_VISITS):
            if not self.queue:
                return True
            self._visit(*self.queue.pop())
        return False

    def _visit(self, name: str, extras: frozenset[str]) -> None:
        dist = self.environment.installed.get(name)
        done = self.visited.setdefault(name, set())
        contexts = ({BASE} | extras) - done
        if dist is None or not contexts:
            return
        done |= contexts
        for raw in dist.requires:
            try:
                requirement = Pep508(raw)
            except InvalidRequirement:
                self.fetched.setdefault(name, UNREADABLE.format(parent=name))
                continue
            if _applies(requirement, contexts, self.environment.markers):
                self._settle(name, requirement)

    def _settle(self, parent: str, requirement: Pep508) -> None:
        name = canonicalize_name(requirement.name)
        dist = self.environment.installed.get(name)
        if requirement.url:
            self.fetched.setdefault(name, URL_REASON.format(parent=parent))
        elif dist is not None and _satisfies(requirement.specifier, dist.version):
            if name not in self.chosen:
                self.kept[name] = dist.version
            self.queue.append((name, _extras(requirement.extras)))
        elif not self._chosen_satisfies(name, requirement):
            self.fetched.setdefault(name, FETCH_REASON.format(parent=parent))

    def _chosen_satisfies(self, name: str, requirement: Pep508) -> bool:
        version = self.chosen.get(name)
        return (
            version is not None
            and not requirement.extras
            and _satisfies(requirement.specifier, version)
        )

    def found(self) -> tuple[list[ResolvedPackage], list[Unresolved]] | None:
        """Return the packages to check and the unresolved ones; None if a name is unusable."""
        eco = self.ecosystem
        kept = [package(eco, n, f"=={v}") or _bare(eco, n) for n, v in sorted(self.kept.items())]
        fetched = {n: _bare(eco, n) for n in sorted(self.fetched)}
        packages = [p for p in (*kept, *fetched.values()) if p is not None]
        if len(packages) != len(kept) + len(fetched):
            return None
        unresolved = [Unresolved(p.ref, self.fetched[n]) for n, p in fetched.items() if p]
        return packages, unresolved


def _bare(ecosystem: Ecosystem, name: str) -> ResolvedPackage | None:
    try:
        return ResolvedPackage(PackageRef(ecosystem.name(name), None, Source.RESOLVER))
    except DomainError:
        return None


def _roots(
    environment: Environment, chosen: Mapping[str, str], refs: Sequence[PackageRef]
) -> list[tuple[str, frozenset[str]]]:
    """Installed resolved packages, with the extras the command asks for."""
    asked: dict[str, set[str]] = {}
    for ref in refs:
        asked.setdefault(ref.name.value, set()).update(_extras(ref.extras))
    found = (n for n in sorted(chosen) if n in environment.installed)
    return [(n, frozenset(asked.get(n, ()))) for n in found]


@dataclass(frozen=True, slots=True)
class PipEnvironment:
    """``pip inspect`` where the real command runs, then pip's walk of what is installed."""

    runner: ProcessRunner
    pypi: Ecosystem
    program: Sequence[str]
    cwd: Path

    def extend(self, first: Resolution, refs: Sequence[PackageRef]) -> Resolution:
        """Add what the installed distributions make pip fetch to a successful resolve."""
        if first.status is not ResolutionStatus.RESOLVED or not first.packages:
            return first
        result = self.runner.run([*self.program, *INSPECT], self.cwd)
        environment = read_inspect(result.stdout, self.pypi) if _usable(result) else None
        if environment is None:
            reason = f"pip inspect of the target environment failed ({first_error(result.stderr)})"
            return fail_closed("pip", self.pypi, refs, first, reason)
        chosen = {p.ref.name.value: _version(p) for p in first.packages}
        walk = _Walk(environment, chosen, self.pypi)
        found = walk.found() if walk.run(_roots(environment, chosen, refs)) else None
        if found is None:
            reason = "pip: the installed requirements could not be followed"
            return fail_closed("pip", self.pypi, refs, first, reason)
        packages, unresolved = found
        second = Resolution(ResolutionStatus.RESOLVED, "pip", tuple(packages), tuple(unresolved))
        return combine(first, second)


def _usable(result: ProcessResult) -> bool:
    return result.returncode == 0 and not result.timed_out and not result.truncated


def _version(resolved: ResolvedPackage) -> str:
    spec = resolved.ref.spec.text if resolved.ref.spec else ""
    return spec.removeprefix("==")
