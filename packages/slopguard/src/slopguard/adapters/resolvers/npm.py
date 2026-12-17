"""npm resolver: ``npm install --package-lock-only`` in a throwaway copy (resolvers.md RS18-RS26).

npm's project is found the way npm finds it (its local prefix, or the workspace root above a
member); its manifests (package.json, the lockfile, .npmrc and every package.json below) are
copied into a temporary directory; npm writes only a lockfile there, never node_modules, and
runs no scripts (``--ignore-scripts``; registry packages are not reified, RS23).
``--allow-git=none`` refuses git dependencies before any git runs (RS22), and a fresh cache with
``--prefer-online`` keeps a project-supplied cache out. The user's tree is never modified.
Any package-source setting in ``npm config ls --json`` (a registry, proxy, TLS trust, cache,
offline mode or config file other than npm's default, RS25) skips resolution. Dependencies on
local folders or tarballs are unresolved, like pip's direct references, and so is every lockfile
entry npm would install from anywhere but a registry host (a path, tarball, git or another
host); one that downloads another package's registry tarball, or links a folder outside the
copy, fails closed.
On Windows npm is a ``.cmd`` file that cmd.exe would re-parse, so npm's own ``npm-cli.js`` is
run with node instead. The install's ``--tag`` and ``--before`` are passed on; with
``--package-lock=false`` the copy holds no lockfile, because ``--package-lock-only`` turns
package-lock back on (definitions.js:1527-1531) and npm would otherwise read it.
"""

import json
import os
import re
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from slopguard.adapters.parsing.npm_config import default_paths, is_source_setting
from slopguard.adapters.parsing.npm_lock import (
    direct_kind,
    install_source,
    locked_identity,
    off_registry,
    tarball_mismatch,
)
from slopguard.adapters.resolvers.common import (
    DIRECT,
    attempts,
    every,
    foreign,
    network_down,
    package,
    project,
    skipped,
    source_issue,
    split,
    unresolved_all,
)
from slopguard.adapters.resolvers.npm_project import (
    copy_project,
    local_dependencies,
    local_prefix,
)
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.errors import DomainError
from slopguard.domain.names import EcosystemId
from slopguard.domain.package import (
    DirectKind,
    DirectReference,
    PackageRef,
    Requirement,
    Source,
    redact_url,
)
from slopguard.ports.parsing import InstallRequest, ParseIssue
from slopguard.ports.resolving import (
    ProcessResult,
    ProcessRunner,
    Resolution,
    ResolutionStatus,
    ResolvedPackage,
    Unresolved,
)

PUBLIC_HOSTS = frozenset({"registry.npmjs.org", ""})
FLAGS = (
    "install", "--package-lock-only", "--ignore-scripts", "--no-audit", "--no-fund",
    "--allow-git=none", "--json",
)  # fmt: skip
QUIET_ENV = {"npm_config_update_notifier": "false", "npm_config_fund": "false"}
NO_LOCKFILE = "--package-lock=false"  # set by the npm command parser
LOCKFILES = ("package-lock.json", "npm-shrinkwrap.json")
_NOT_FOUND = re.compile(r"404 Not Found - GET https?://[^/\s]+/(\S+?) - ")
_NETWORK_CODES = frozenset({"ENOTFOUND", "ECONNREFUSED", "ETIMEDOUT", "EAI_AGAIN", "ECONNRESET"})
_CACHE_MISS = "ENOTCACHED"  # a cache miss is never "no network" (R2-r1-7)
UNREADABLE_CONFIG = "could not read npm's configuration"
NO_WORKSPACE_ROOT = "npm: could not tell which workspace root npm would use"


class NpmResolver:
    """Implements DependencyResolver for npm and npx; ``cwd`` is where the user runs npm."""

    def __init__(self, runner: ProcessRunner, npm: Ecosystem, cwd: Path) -> None:
        self._runner = runner
        self._npm = npm
        self._cwd = cwd

    @property
    def tools(self) -> frozenset[str]:
        return frozenset({"npm", "npx"})

    def resolve(self, request: InstallRequest, requirements: Sequence[Requirement]) -> Resolution:
        del requirements  # npm reads the project's own files from the copy
        refs, direct = split(request.requirements, self._npm.id)
        prepared = self._prepare(request.tool)
        if prepared is None:  # fail closed: npm would read a project slopguard cannot place
            return unresolved_all("npm", self._npm.id, refs, NO_WORKSPACE_ROOT, direct)
        if isinstance(prepared, Resolution):
            return prepared
        command, root = prepared
        with tempfile.TemporaryDirectory(prefix="slopguard-npm-") as temp:
            work, cache = Path(temp) / "project", Path(temp) / "cache"
            work.mkdir()
            local = self._copy(request, root, work)
            if local is None:
                reason = "npm: the project could not be copied"
                return unresolved_all("npm", self._npm.id, refs, reason, direct)
            options = tuple(o for o in request.resolver_options if o != NO_LOCKFILE)
            step = _NpmStep(self._runner, self._npm, tuple(command), work, cache, options)
            return attempts(step, refs, [*direct, *local])

    def _copy(self, request: InstallRequest, root: Path, work: Path) -> list[Unresolved] | None:
        """Copy the project when the install reads it; its local dependencies are unresolved."""
        if not request.optional_manifests:
            return []
        manifests = copy_project(root, work)
        if manifests is None:
            return None
        if NO_LOCKFILE in request.resolver_options:
            for name in LOCKFILES:
                (work / name).unlink(missing_ok=True)
        return [_local(self._npm, n, s) for n, s in local_dependencies(work, manifests)]

    def _prepare(self, tool: str) -> tuple[list[str], Path] | Resolution | None:
        """Return the npm command line and project root, or why resolution is skipped.

        None when the workspace root npm would use cannot be told (fail closed).
        """
        command = self._command()
        if command is None:
            return skipped(tool, "npm (or node) is not on PATH")
        found = self._configuration(command)
        if found is None:
            return None
        if isinstance(found, str):
            return skipped(tool, found)
        root, config = found
        issues = _configured_sources(config)
        if issues:
            return skipped(tool, "npm's configuration sets a package source", issues)
        return command, root

    def _command(self) -> list[str] | None:
        npm = self._runner.which("npm")
        if npm is None or os.name != "nt":
            return None if npm is None else [npm]
        node = self._runner.which("node")
        cli = Path(npm).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
        return [node, str(cli)] if node is not None and cli.is_file() else None

    def _configuration(self, command: list[str]) -> tuple[Path, dict[str, object]] | str | None:
        """Read npm's configuration where npm reads it; a workspace member defers to its root.

        Returns why it could not be read, or None when npm answers that the folder is a
        workspace member but the root it would use cannot be told.
        """
        root = local_prefix(self._cwd)
        config = self._config_ls(command, root)
        if _error(config) == "ENOWORKSPACES":
            above = self._workspace_root(command, root)
            config = self._config_ls(command, above) if above is not None else None
            if above is None or config is None or "error" in config:
                return None
            root = above
        if config is None or "error" in config:
            return UNREADABLE_CONFIG
        return root, config

    def _workspace_root(self, command: list[str], prefix: Path) -> Path | None:
        """Ask npm for the workspace root above a member (``npm prefix``, BN15).

        npm walks up from its local prefix to the first folder whose expanded workspaces
        include it, which only npm's own glob expansion can tell; the answer must be a folder
        above the member.
        """
        result = self._runner.run([*command, "prefix"], prefix, env=_env())
        lines = result.stdout.strip().splitlines()
        if result.returncode != 0 or len(lines) != 1 or not Path(lines[0]).is_absolute():
            return None
        root = Path(lines[0])
        above = {p.resolve() for p in prefix.parents}
        return root if root.resolve() in above else None

    def _config_ls(self, command: list[str], cwd: Path) -> dict[str, object] | None:
        result = self._runner.run([*command, "config", "ls", "--json"], cwd, env=_env())
        return _json_object(result.stdout)


def _configured_sources(config: dict[str, object]) -> list[ParseIssue]:
    """Each package-source setting whose value is not npm's default (npm_config)."""
    defaults = default_paths(config, os.environ)
    keys = sorted(k for k, v in config.items() if is_source_setting(k, v, defaults))
    return [source_issue(f"npm configuration sets {key}") for key in keys]


def _local(npm: Ecosystem, name: str, spec: str) -> Unresolved:
    """Leave a dependency on a local folder or tarball unresolved, like pip's direct ones."""
    return _reference(npm, name, DirectKind.PATH, spec.strip(), Source.MANIFEST)


def _reference(
    npm: Ecosystem, name: object, kind: DirectKind, target: str, source: Source
) -> Unresolved:
    """Leave a direct reference unresolved; the project stands in when it cannot be built."""
    try:
        named = npm.name(name) if isinstance(name, str) else None
        reference = DirectReference(npm.id, kind, redact_url(target), source, named)
    except DomainError:
        reference = project(npm.id)
    return Unresolved(reference, DIRECT)


@dataclass(frozen=True, slots=True)
class _NpmStep:
    """``npm install --package-lock-only`` in the throwaway copy (implements Step)."""

    runner: ProcessRunner
    npm: Ecosystem
    command: tuple[str, ...]
    work: Path
    cache: Path  # fresh and empty: a cache named by the project is never read
    options: tuple[str, ...] = ()  # the install's resolution options (--tag, --before)
    tool: str = "npm"
    without_names: bool = True  # a bare install resolves the copied project

    @property
    def ecosystem(self) -> EcosystemId:
        return self.npm.id

    def run(self, refs: Sequence[PackageRef]) -> ProcessResult:
        specs = ["--", *map(_spec, refs)] if refs else []
        flags = [*FLAGS, "--prefer-online", f"--cache={self.cache}", *self.options]
        return self.runner.run([*self.command, *flags, *specs], self.work, env=_env())

    def offline(self, result: ProcessResult) -> bool:
        code = _error(_json_object(result.stdout))
        if code == _CACHE_MISS or _CACHE_MISS in result.stderr:
            return False
        return code in _NETWORK_CODES or network_down(result.stderr)

    def missing(self, result: ProcessResult, refs: Sequence[PackageRef]) -> list[PackageRef]:
        names = {unquote(n) for n in _NOT_FOUND.findall(result.stdout + result.stderr)}
        return [r for r in refs if r.name.value in names]

    def read(
        self, result: ProcessResult, refs: Sequence[PackageRef], done: Sequence[Unresolved]
    ) -> Resolution:
        del result
        entries = _lock_entries(self.work) or {}
        direct = [u for k, v in entries.items() if (u := _direct(self.npm, k, v)) is not None]
        registry = (self._entry(k, v) for k, v in entries.items() if not _is_direct(v))
        packages = every(registry) if entries else None
        if packages is None:
            reason = "npm: unreadable package-lock.json"
            return unresolved_all("npm", self.ecosystem, refs, reason, done)
        issues = foreign("npm", packages, PUBLIC_HOSTS)
        return Resolution(ResolutionStatus.RESOLVED, "npm", packages, (*done, *direct), issues)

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


def _is_direct(entry: object) -> bool:
    """Whether npm installs an entry from a path, tarball, git or another host (npm_lock)."""
    return isinstance(entry, dict) and off_registry(install_source(entry))


def _direct(npm: Ecosystem, key: str, entry: object) -> Unresolved | None:
    """Leave an entry installed from outside the registry unresolved, like a direct reference."""
    resolved = install_source(entry) if isinstance(entry, dict) else None
    if not isinstance(entry, dict) or not isinstance(resolved, str) or not off_registry(resolved):
        return None
    name, _ = locked_identity(key, entry)
    kind = direct_kind(resolved) or DirectKind.URL
    return _reference(npm, name, kind, resolved, Source.LOCKFILE)


def _lock_entries(work: Path) -> dict[str, object] | None:
    """Return the installed-package entries of a lockfile; None when it is unreadable.

    A link to a folder whose package.json is not in the copy is unreadable too: npm in the
    copy could not see what the real install would take from that folder.
    """
    try:
        lock = _json_object((work / "package-lock.json").read_text(encoding="utf-8"))
    except OSError:
        return None
    entries = lock.get("packages") if lock is not None else None
    if not isinstance(entries, dict):
        return None
    if not _links_copied(work, entries.values()):
        return None
    return {k: v for k, v in entries.items() if _is_package(k, v)}


def _links_copied(work: Path, entries: Iterable[object]) -> bool:
    links = [e for e in entries if isinstance(e, dict) and e.get("link") is True]
    return all(_copied(work, link.get("resolved")) for link in links)


def _copied(work: Path, target: object) -> bool:
    """Whether a link target is a folder inside the copy that holds a copied package.json."""
    if not isinstance(target, str) or not target or target.startswith(("/", "\\")):
        return False
    parts = target.replace("\\", "/").split("/")
    if ".." in parts or ":" in target:
        return False
    return (work / target / "package.json").is_file()


def _is_package(key: str, entry: object) -> bool:
    """Installed packages; not the root, workspace folders or links to copied folders.

    A malformed entry is kept, so that reading it fails closed.
    """
    if "node_modules/" not in key:
        return False
    return not isinstance(entry, dict) or entry.get("link") is not True


def _json_object(text: str) -> dict[str, object] | None:
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _spec(ref: PackageRef) -> str:
    return f"{ref.name.value}@{ref.spec.text}" if ref.spec else ref.name.value


def _error(output: Mapping[str, object] | None) -> str:
    """Return the ``error.code`` of npm's ``--json`` output, or ''."""
    error = (output or {}).get("error")
    code = error.get("code") if isinstance(error, Mapping) else None
    return code if isinstance(code, str) else ""


def _env() -> dict[str, str]:
    return {**os.environ, **QUIET_ENV}
