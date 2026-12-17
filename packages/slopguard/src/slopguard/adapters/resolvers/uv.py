"""uv resolver: ``uv pip compile --no-build`` on the names alone (resolvers.md RS27-RS40).

The requirements as written (pins, extras, markers; never the user's files or project) go to
``uv pip compile`` on stdin, in an empty temporary directory, with ``--no-build`` so no build
backend runs and ``--no-config`` so no project or user configuration applies (a configured
index is reported by the fast parse and skips this step). Resolution options (``--prerelease``,
``--resolution``...) and ``-c`` constraint files are passed on (bypass review R2-r1-6).
``uv add`` and ``uv lock`` are never run: they build the project itself (RS36). uv prints no
download URLs here, so origins are unknown.

``uv pip install`` keeps an installed distribution that satisfies a requirement and follows its
installed metadata, which the compile never sees. So the same requirements then go to
``uv pip install --dry-run --no-build`` where the real command runs, with its environment
options and configuration, and every package it would install is checked too (installed.py,
bypass review R2-r2-3). uv refuses a direct URL in a dependency's metadata, and ``--no-build``
stops any build, so this step runs no package code either.
"""

import re
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from slopguard.adapters.resolvers.common import (
    attempts,
    every,
    forwarded,
    package,
    python_specs,
    skipped,
    split,
    unresolved_all,
)
from slopguard.adapters.resolvers.installed import combine, program_argv
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.names import EcosystemId
from slopguard.domain.package import PackageRef, Requirement
from slopguard.ports.parsing import InstallRequest
from slopguard.ports.resolving import (
    ProcessResult,
    ProcessRunner,
    Resolution,
    ResolutionStatus,
    ResolvedPackage,
    Unresolved,
)

FLAGS = ("pip", "compile", "--no-build", "--no-header", "--no-annotate", "--no-config")
STDIN = "-"  # the requirements come on stdin
# names carry no hashes: ``require-hashes`` in uv.toml would refuse them (``--no-require-hashes``)
DRY_RUN = ("pip", "install", "--dry-run", "--no-build", "--no-require-hashes")
NO_CHANGES = "Would make no changes"
_WOULD_INSTALL = re.compile(r"^Would install (?P<count>\d+) packages?$")
_CHANGE = re.compile(r"^ (?P<sign>[-+]) (?P<spec>\S+)$")
_PINNED = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)==(?P<version>[^\s;]+)\s*(?:;.*)?$")
_MISSING = re.compile(r"Because ([A-Za-z0-9][A-Za-z0-9._-]*) was not found in the package registry")
# uv's own sign of a connection failure (resolvers.md RS47): an error or cause line that is one
# of reqwest's or hyper's transport errors. Requirement text never starts such a line (RS48).
_NETWORK = re.compile(
    r"^\s*(?:error|cause|Caused by): (?:Request failed after \d+ retries|error sending request "
    r"for url|client error \(Connect\)|tcp connect error|dns error|failed to lookup address "
    r"information|operation timed out)",
    re.MULTILINE,
)


class UvResolver:
    """Implements DependencyResolver for uv (``uv pip install`` and ``uv add``)."""

    def __init__(self, runner: ProcessRunner, pypi: Ecosystem, project: Path | None = None) -> None:
        self._runner = runner
        self._pypi = pypi
        self._project = project  # where the real command runs (default: the current directory)

    @property
    def tools(self) -> frozenset[str]:
        return frozenset({"uv"})

    def resolve(self, request: InstallRequest, requirements: Sequence[Requirement]) -> Resolution:
        program = program_argv(self._runner, request)
        if program is None:
            return skipped(request.tool, "uv is not on PATH")
        refs, direct = split(requirements, self._pypi.id)
        options = forwarded(request, "--constraints")
        with tempfile.TemporaryDirectory(prefix="slopguard-uv-") as work:
            step = _UvStep(self._runner, self._pypi, tuple(program), Path(work), options)
            first = attempts(step, refs, direct)
        if not request.follows_installed or not _usable(first):
            return first
        cwd = self._project or Path.cwd()
        target = (*options, *request.environment_options)
        in_place = _UvTargetStep(self._runner, self._pypi, tuple(program), cwd, target)
        done = {u.requirement for u in first.unresolved}
        return combine(first, attempts(in_place, [r for r in refs if r not in done], ()))


def _usable(resolution: Resolution) -> bool:
    return resolution.status is ResolutionStatus.RESOLVED and bool(resolution.packages)


@dataclass(frozen=True, slots=True)
class _UvStep:
    """``uv pip compile --no-build`` in an empty directory (implements Step)."""

    runner: ProcessRunner
    pypi: Ecosystem
    program: tuple[str, ...]
    work: Path
    options: tuple[str, ...] = ()
    tool: str = "uv"
    without_names: bool = False

    @property
    def ecosystem(self) -> EcosystemId:
        return self.pypi.id

    def run(self, refs: Sequence[PackageRef]) -> ProcessResult:
        stdin = "".join(f"{spec}\n" for spec in python_specs(refs))
        argv = [*self.program, *FLAGS, *self.options, STDIN]
        return self.runner.run(argv, self.work, stdin=stdin)

    def offline(self, result: ProcessResult) -> bool:
        return _NETWORK.search(result.stderr) is not None

    def missing(self, result: ProcessResult, refs: Sequence[PackageRef]) -> list[PackageRef]:
        names = {self.pypi.normalise(n) for n in _MISSING.findall(result.stderr)}
        return [r for r in refs if r.name.value in names]

    def read(
        self, result: ProcessResult, refs: Sequence[PackageRef], done: Sequence[Unresolved]
    ) -> Resolution:
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        packages = every(self._line(line) for line in lines if not line.startswith("#"))
        if packages is None:
            reason = "uv: unreadable compile output"
            return unresolved_all("uv", self.ecosystem, refs, reason, done)
        return Resolution(ResolutionStatus.RESOLVED, "uv", packages, tuple(done))

    def _line(self, line: str) -> ResolvedPackage | None:
        match = _PINNED.match(line)
        if match is None:
            return None  # a direct reference or an option line: fail closed
        return package(self.pypi, match["name"], f"=={match['version']}")


@dataclass(frozen=True, slots=True)
class _UvTargetStep(_UvStep):
    """``uv pip install --dry-run --no-build`` where the real command runs (``work``)."""

    def run(self, refs: Sequence[PackageRef]) -> ProcessResult:
        argv = [*self.program, *DRY_RUN, *self.options, "--", *python_specs(refs)]
        return self.runner.run(argv, self.work)

    def read(
        self, result: ProcessResult, refs: Sequence[PackageRef], done: Sequence[Unresolved]
    ) -> Resolution:
        installs = _would_install(result.stderr)
        packages = None if installs is None else every(self._line(spec) for spec in installs)
        if packages is None:
            reason = "uv: unreadable --dry-run output for the target environment"
            return unresolved_all("uv", self.ecosystem, refs, reason, done)
        return Resolution(ResolutionStatus.RESOLVED, "uv", packages, tuple(done))


def _would_install(stderr: str) -> list[str] | None:
    """Return the ``+ name==version`` specs, if uv's own count (or "no changes") agrees."""
    lines = [line.rstrip() for line in stderr.splitlines()]
    installs = _changes(lines)
    if installs is None:
        return None
    counts = [int(m["count"]) for m in map(_WOULD_INSTALL.match, lines) if m]
    if counts == [len(installs)] or (not installs and not counts and NO_CHANGES in lines):
        return installs
    return None


def _changes(lines: Sequence[str]) -> list[str] | None:
    """Return the installed specs of the indented change lines; None for any other shape."""
    changes = [_CHANGE.match(line) for line in lines if line.startswith(" ")]
    if not all(changes):
        return None  # an indented line of another shape: fail closed
    return [m["spec"] for m in changes if m and m["sign"] == "+"]
