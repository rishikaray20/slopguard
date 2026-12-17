"""pip resolver: ``pip install --dry-run --report -`` with wheels only (resolvers.md).

Only registry requirements are passed, as written (pins, extras, markers), never the user's
requirement files, which may re-enable sdists (RS13); with ``--only-binary :all:`` so no build
backend runs for index packages (RS6) and ``--ignore-installed`` so the whole set is reported
(RS1). Options that change the resolution (``--pre``, ``--python-version``...) and ``-c``
constraint files, already checked for option lines, are passed on (bypass review R2-r1-6).
Direct references are never resolved: pip would build them even with ``--only-binary`` (RS7,
RS8). A non-default index, proxy or CA bundle in pip's own configuration (``pip config list``,
RS16) skips resolution, because wheels from other indexes may carry direct-URL dependencies
that pip would build (RS9); a setting that makes pip read or build more than the command shows
stops the install. Every step runs the pip program of the real command, and the environment it
installs into is then inspected (installed.py, bypass review R2-r2-3).
"""

import json
import re
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from slopguard.adapters.resolvers.common import (
    attempts,
    every,
    foreign,
    forwarded,
    package,
    python_specs,
    skipped,
    source_issue,
    split,
    unresolved_all,
)
from slopguard.adapters.resolvers.installed import PipEnvironment, program_argv
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.names import EcosystemId
from slopguard.domain.package import PackageRef, Requirement
from slopguard.ports.parsing import InstallRequest, ParseIssue
from slopguard.ports.resolving import (
    ProcessResult,
    ProcessRunner,
    Resolution,
    ResolutionStatus,
    ResolvedPackage,
    Unresolved,
)

PUBLIC_HOSTS = frozenset({"files.pythonhosted.org"})
REPORT_VERSION = "1"
FLAGS = (
    "install", "--dry-run", "--report", "-", "--quiet", "--ignore-installed",
    "--only-binary", ":all:", "--disable-pip-version-check", "--no-input",
)  # fmt: skip
# Keys of ``pip config list`` (``<variant>.<key>='<value>'``) that change where packages come from.
_SOURCE_KEYS = frozenset(
    {
        "index-url", "extra-index-url", "find-links", "no-index", "trusted-host", "pypi-url",
        "proxy", "cert", "client-cert",
    }
)  # fmt: skip
# Keys that make pip read, build or run more than the command shows (bypass review round 1).
_UNCHECKED_KEYS = frozenset(
    {"requirement", "editable", "constraint", "group", "build-constraint", "no-binary", "python"}
)
_CONFIG_LINE = re.compile(r"^[\w:.-]*?\.(?P<key>[a-z-]+)=", re.MULTILINE)
_MISSING = re.compile(r"No matching distribution found for ([A-Za-z0-9][A-Za-z0-9._-]*)")
# pip's own sign of a connection failure (resolvers.md RS47): urllib3's retry warning, or the
# OSError a failed download ends with. Each starts a line; the requirement text pip echoes
# (names, extras, markers: no line breaks, RS48) never does.
_NETWORK = re.compile(
    r"^(?:WARNING: Retrying \(Retry\(.*\)\) after connection broken by '(?:NewConnectionError|"
    r"ConnectTimeoutError|ReadTimeoutError|NameResolutionError|ProxyError|SSLError|ProtocolError)"
    r"|ERROR: Could not install packages due to an OSError: HTTPS?ConnectionPool\()",
    re.MULTILINE,
)


class PipResolver:
    """Implements DependencyResolver for pip (Python packages only)."""

    def __init__(self, runner: ProcessRunner, pypi: Ecosystem, project: Path | None = None) -> None:
        self._runner = runner
        self._pypi = pypi
        self._project = project  # where the real command runs (default: the current directory)

    @property
    def tools(self) -> frozenset[str]:
        return frozenset({"pip", "pip3"})

    def resolve(self, request: InstallRequest, requirements: Sequence[Requirement]) -> Resolution:
        program = program_argv(self._runner, request)
        if program is None:
            typed = request.program[0] if request.program else request.tool
            return skipped(request.tool, f"{typed} is not on PATH")
        configured = self._configured(program)
        if configured:
            return skipped(request.tool, "pip's configuration sets a package source", configured)
        refs, direct = split(requirements, self._pypi.id)
        options = forwarded(request, "--constraint")
        with tempfile.TemporaryDirectory(prefix="slopguard-pip-") as work:
            step = _PipStep(self._runner, self._pypi, tuple(program), Path(work), options)
            resolution = attempts(step, refs, direct)
        if not request.follows_installed:
            return resolution
        target = PipEnvironment(self._runner, self._pypi, program, self._project or Path.cwd())
        return target.extend(resolution, refs)

    def _configured(self, program: Sequence[str]) -> list[ParseIssue]:
        with tempfile.TemporaryDirectory(prefix="slopguard-pip-") as work:
            result = self._runner.run([*program, "config", "list"], Path(work))
        keys = {m["key"] for m in _CONFIG_LINE.finditer(result.stdout)}
        sources = [source_issue(f"pip configuration sets {k}") for k in sorted(keys & _SOURCE_KEYS)]
        unchecked = [
            ParseIssue("resolver", f"pip configuration sets {k}; it is not checked")
            for k in sorted(keys & _UNCHECKED_KEYS)
        ]
        return [*sources, *unchecked]


@dataclass(frozen=True, slots=True)
class _PipStep:
    """``pip install --dry-run --report -`` in an empty directory (implements Step)."""

    runner: ProcessRunner
    pypi: Ecosystem
    program: tuple[str, ...]
    work: Path
    options: tuple[str, ...] = ()
    tool: str = "pip"
    without_names: bool = False

    @property
    def ecosystem(self) -> EcosystemId:
        return self.pypi.id

    def run(self, refs: Sequence[PackageRef]) -> ProcessResult:
        argv = [*self.program, *FLAGS, *self.options, "--", *python_specs(refs)]
        return self.runner.run(argv, self.work)

    def offline(self, result: ProcessResult) -> bool:
        return _NETWORK.search(result.stderr) is not None

    def missing(self, result: ProcessResult, refs: Sequence[PackageRef]) -> list[PackageRef]:
        """Return the requirements pip names as having no usable distribution (RS14, RS15)."""
        names = {self.pypi.normalise(n) for n in _MISSING.findall(result.stderr)}
        return [r for r in refs if r.name.value in names]

    def read(
        self, result: ProcessResult, refs: Sequence[PackageRef], done: Sequence[Unresolved]
    ) -> Resolution:
        items = _report_items(result.stdout)
        found = every(self._item(i) for i in items) if items is not None else None
        if found is None:
            reason = "pip: unreadable --report output"
            return unresolved_all("pip", self.ecosystem, refs, reason, done)
        issues = foreign("pip", found, PUBLIC_HOSTS)
        return Resolution(ResolutionStatus.RESOLVED, "pip", found, tuple(done), issues)

    def _item(self, item: dict[str, object]) -> ResolvedPackage | None:
        metadata, info = item.get("metadata"), item.get("download_info")
        if not isinstance(metadata, dict) or not isinstance(info, dict) or item.get("is_direct"):
            return None
        version = metadata.get("version")
        pin = f"=={version}" if isinstance(version, str) else None
        return package(self.pypi, metadata.get("name"), pin, info.get("url", ""))


def _report_items(stdout: str) -> list[dict[str, object]] | None:
    """Return the ``install`` list of a version-1 report (RS1, RS2); None for anything else."""
    try:
        report = json.loads(stdout)
    except ValueError:
        return None
    if not isinstance(report, dict) or report.get("version") != REPORT_VERSION:
        return None
    items = report.get("install")
    if not isinstance(items, list):
        return None
    return items if all(isinstance(i, dict) for i in items) else None
