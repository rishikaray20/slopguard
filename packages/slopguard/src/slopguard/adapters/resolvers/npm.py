"""npm resolver: ``npm install --package-lock-only`` in a throwaway copy (resolvers.md RS18-RS26).

The project's manifests (package.json, the lockfile, .npmrc and workspace members'
package.json) are copied into a temporary directory; npm writes only a lockfile there, never
node_modules, and runs no scripts (``--ignore-scripts``; registry packages are not reified,
RS23). ``--allow-git=none`` refuses git dependencies before any git runs (RS22). The user's tree
is never modified. A registry other than the public one (``npm config ls --json``, RS25) skips
resolution. On Windows npm is a ``.cmd`` file that cmd.exe would re-parse, so npm's own
``npm-cli.js`` is run with node instead.
"""

import json
import os
import re
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from slopguard.adapters.parsing.npm_lock import locked_identity, tarball_mismatch
from slopguard.adapters.resolvers.common import (
    attempts,
    every,
    foreign,
    network_down,
    package,
    skipped,
    source_issue,
    split,
    unresolved_all,
)
from slopguard.adapters.resolvers.npm_project import copy_project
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

PUBLIC_REGISTRY = "https://registry.npmjs.org/"
PUBLIC_HOSTS = frozenset({"registry.npmjs.org", ""})
FLAGS = (
    "install", "--package-lock-only", "--ignore-scripts", "--no-audit", "--no-fund",
    "--allow-git=none", "--json",
)  # fmt: skip
QUIET_ENV = {"npm_config_update_notifier": "false", "npm_config_fund": "false"}
_NOT_FOUND = re.compile(r"404 Not Found - GET https?://[^/\s]+/(\S+?) - ")
_NETWORK_CODES = frozenset(
    {"ENOTFOUND", "ECONNREFUSED", "ETIMEDOUT", "EAI_AGAIN", "ENOTCACHED", "ECONNRESET"}
)


class NpmResolver:
    """Implements DependencyResolver for npm and npx."""

    def __init__(self, runner: ProcessRunner, npm: Ecosystem, project: Path) -> None:
        self._runner = runner
        self._npm = npm
        self._project = project

    @property
    def tools(self) -> frozenset[str]:
        return frozenset({"npm", "npx"})

    def resolve(self, request: InstallRequest, requirements: Sequence[Requirement]) -> Resolution:
        del requirements  # npm reads the project's own files from the copy
        command = self._prepare(request.tool)
        if isinstance(command, Resolution):
            return command
        refs, direct = split(request.requirements, self._npm.id)
        with tempfile.TemporaryDirectory(prefix="slopguard-npm-") as work:
            if request.optional_manifests and not copy_project(self._project, Path(work)):
                reason = "npm: the project could not be copied"
                return unresolved_all("npm", self._npm.id, refs, reason, direct)
            step = _NpmStep(self._runner, self._npm, tuple(command), Path(work))
            return attempts(step, refs, direct)

    def _prepare(self, tool: str) -> list[str] | Resolution:
        """Return the npm command line to use, or why resolution is skipped."""
        command = self._command()
        if command is None:
            return skipped(tool, "npm (or node) is not on PATH")
        configured = self._configured_sources(command)
        if configured is None:
            return skipped(tool, "could not read npm's configuration")
        if configured:
            return skipped(tool, "npm's configuration sets a registry", configured)
        return command

    def _command(self) -> list[str] | None:
        npm = self._runner.which("npm")
        if npm is None or os.name != "nt":
            return None if npm is None else [npm]
        node = self._runner.which("node")
        cli = Path(npm).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
        return [node, str(cli)] if node is not None and cli.is_file() else None

    def _configured_sources(self, command: list[str]) -> list[ParseIssue] | None:
        result = self._runner.run([*command, "config", "ls", "--json"], self._project, env=_env())
        config = _json_object(result.stdout)
        if config is None:
            return None
        keys = [k for k in config if k.endswith(":registry")]
        if str(config.get("registry", PUBLIC_REGISTRY)).rstrip("/") + "/" != PUBLIC_REGISTRY:
            keys.append("registry")
        return [source_issue(f"npm configuration sets {key}") for key in sorted(keys)]


@dataclass(frozen=True, slots=True)
class _NpmStep:
    """``npm install --package-lock-only`` in the throwaway copy (implements Step)."""

    runner: ProcessRunner
    npm: Ecosystem
    command: tuple[str, ...]
    work: Path
    tool: str = "npm"
    without_names: bool = True  # a bare install resolves the copied project

    @property
    def ecosystem(self) -> EcosystemId:
        return self.npm.id

    def run(self, refs: Sequence[PackageRef]) -> ProcessResult:
        specs = ["--", *map(_spec, refs)] if refs else []
        return self.runner.run([*self.command, *FLAGS, *specs], self.work, env=_env())

    def offline(self, result: ProcessResult) -> bool:
        return _error_code(result.stdout) in _NETWORK_CODES or network_down(result.stderr)

    def missing(self, result: ProcessResult, refs: Sequence[PackageRef]) -> list[PackageRef]:
        names = {unquote(n) for n in _NOT_FOUND.findall(result.stdout + result.stderr)}
        return [r for r in refs if r.name.value in names]

    def read(
        self, result: ProcessResult, refs: Sequence[PackageRef], done: Sequence[Unresolved]
    ) -> Resolution:
        del result
        entries = _lock_entries(self.work / "package-lock.json")
        packages = every(self._entry(k, v) for k, v in entries.items()) if entries else None
        if packages is None:
            reason = "npm: unreadable package-lock.json"
            return unresolved_all("npm", self.ecosystem, refs, reason, done)
        issues = foreign("npm", packages, PUBLIC_HOSTS)
        return Resolution(ResolutionStatus.RESOLVED, "npm", packages, tuple(done), issues)

    def _entry(self, key: str, entry: object) -> ResolvedPackage | None:
        """Read a lockfile entry; an alias (``npm:real@1``) keeps the real name in ``name``.

        A registry tarball that is not the entry's own package voids the entry (npm_lock).
        """
        if not isinstance(entry, dict):
            return None
        name, version = locked_identity(key, entry)
        resolved = entry.get("resolved", "")
        if tarball_mismatch(resolved, name, version):
            return None
        return package(self.npm, name, version, resolved)


def _lock_entries(path: Path) -> dict[str, object] | None:
    """Return the installed-package entries of a lockfile; None when it is unreadable."""
    try:
        lock = _json_object(path.read_text(encoding="utf-8"))
    except OSError:
        return None
    entries = lock.get("packages") if lock is not None else None
    if not isinstance(entries, dict):
        return None
    return {k: v for k, v in entries.items() if _is_package(k, v)}


def _is_package(key: str, entry: object) -> bool:
    """Installed packages; not the root, workspace folders, links or local ``file:`` copies.

    Local folders and tarballs are direct references, which the check already reports from
    package.json; their names are not registry names. A malformed entry is kept, so that
    reading it fails closed.
    """
    if "node_modules/" not in key:
        return False
    if not isinstance(entry, dict):
        return True
    resolved = entry.get("resolved", "")
    local = isinstance(resolved, str) and resolved.startswith("file:")
    return entry.get("link") is not True and not local


def _json_object(text: str) -> dict[str, object] | None:
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _spec(ref: PackageRef) -> str:
    return f"{ref.name.value}@{ref.spec.text}" if ref.spec else ref.name.value


def _error_code(stdout: str) -> str:
    error = (_json_object(stdout) or {}).get("error")
    code = error.get("code") if isinstance(error, Mapping) else None
    return code if isinstance(code, str) else ""


def _env() -> dict[str, str]:
    return {**os.environ, **QUIET_ENV}
