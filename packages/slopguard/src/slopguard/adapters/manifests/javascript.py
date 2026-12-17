"""JavaScript manifests: package.json, package-lock.json, pnpm-lock.yaml and yarn.lock."""

import json
import re
from collections.abc import Iterable
from pathlib import PurePath

import yaml

from slopguard.adapters.parsing.npm_lock import (
    REGISTRY_HOSTS,
    direct_kind,
    host,
    is_web,
    locked_identity,
    off_registry,
    tarball_mismatch,
)
from slopguard.adapters.parsing.npm_manifest import dependency_specs, override_specs
from slopguard.adapters.parsing.npm_spec import parse_npm_spec
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.errors import DomainError
from slopguard.domain.names import EcosystemId
from slopguard.domain.package import (
    DirectReference,
    PackageRef,
    Requirement,
    Source,
    redact_url,
)
from slopguard.ports.parsing import IssueKind, ParsedRequirements, ParseIssue

_YARN_ENTRY = re.compile(r'^"?(?P<name>@?[^@"\s,][^@"\s,]*)@')
SWAPPED_TARBALL = "lockfile entry downloads a registry tarball other than the package it names"
UNKNOWN_DOWNLOAD = "lockfile entry installs from a source slopguard does not recognise"


def _json(filename: str, text: str) -> dict[str, object] | ParseIssue:
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, RecursionError):
        return ParseIssue(filename, "invalid JSON")
    return data if isinstance(data, dict) else ParseIssue(filename, "expected a JSON object")


class _JsParser:
    filenames: frozenset[str] = frozenset()

    def __init__(self, npm: Ecosystem, pypi: Ecosystem) -> None:
        self._npm = npm
        self._pypi = pypi

    @property
    def ecosystem(self) -> EcosystemId:
        return self._npm.id

    def handles(self, filename: str) -> bool:
        return PurePath(filename).name in self.filenames

    def _locked(self, names: Iterable[str], filename: str) -> ParsedRequirements:
        def one(name: str) -> Requirement | ParseIssue:
            if not self._npm.is_valid(name):
                return ParseIssue(filename, "invalid package name in lockfile")
            return PackageRef(self._npm.name(name), None, Source.LOCKFILE)

        return ParsedRequirements.of(one(n) for n in dict.fromkeys(names))


class PackageJsonParser(_JsParser):
    """Dependencies and ``overrides`` (which replace specs anywhere in the tree)."""

    filenames = frozenset({"package.json"})

    def parse(self, filename: str, text: str) -> ParsedRequirements:
        data = _json(filename, text)
        if isinstance(data, ParseIssue):
            return ParsedRequirements((), (data,))
        overrides = list(override_specs(data))
        pairs = [*dependency_specs(data), *((n, s) for n, s in overrides if n is not None)]
        bad = [ParseIssue(filename, reason) for name, reason in overrides if name is None]
        return ParsedRequirements.of(
            [
                *(
                    parse_npm_spec(
                        f"{name}@{spec}" if spec else name,
                        Source.MANIFEST,
                        self._npm,
                        self._pypi,
                        filename,
                    )
                    for name, spec in pairs
                ),
                *bad,
            ]
        )


def _lock_entries(data: dict[str, object]) -> list[tuple[str, dict[str, object]]]:
    """List v2/v3 ``packages`` (``node_modules/<name>`` keys), else the v1 ``dependencies``."""
    packages = data.get("packages")
    if isinstance(packages, dict):
        found = {k: v for k, v in packages.items() if "node_modules/" in k}
    else:
        deps = data.get("dependencies")
        found = deps if isinstance(deps, dict) else {}
    return [(str(k), v if isinstance(v, dict) else {}) for k, v in found.items()]


def _download_issue(filename: str, key: str, entry: dict[str, object]) -> ParseIssue | None:
    """Flag a registry tarball of another package (UNCHECKED) or another host (SOURCE)."""
    resolved = entry.get("resolved")
    if tarball_mismatch(resolved, *locked_identity(key, entry)):
        return ParseIssue(filename, SWAPPED_TARBALL)
    where = host(resolved) if isinstance(resolved, str) else ""
    if where in {"", *REGISTRY_HOSTS}:
        return None
    return ParseIssue(filename, f"lockfile downloads from {where}", IssueKind.SOURCE)


def _off_registry_source(entry: dict[str, object], version: object) -> str | None:
    """Return where an entry installs from when that is not a registry or another web host.

    lockfile v1 writes a git or local source as the ``version`` and may omit ``resolved``.
    A link inside the project (a workspace member or ``file:`` folder, which package.json
    already names) is left to package.json.
    """
    resolved = entry.get("resolved")
    if entry.get("link") is True:
        return _outside(resolved)
    if not resolved and isinstance(version, str) and direct_kind(version) is not None:
        return version
    if not isinstance(resolved, str) or not off_registry(resolved):
        return None
    return None if is_web(resolved) else resolved  # another web host is a SOURCE finding


def _outside(target: object) -> str | None:
    """Return a link target that is not a folder inside the project ('' if it is no text)."""
    if _inside(target):
        return None
    return target if isinstance(target, str) else ""


def _inside(target: object) -> bool:
    """Whether a link target is a folder inside the project (relative, without ``..``)."""
    if not isinstance(target, str) or not target or target.startswith(("/", "\\")):
        return False
    return ".." not in target.replace("\\", "/").split("/") and ":" not in target


class PackageLockParser(_JsParser):
    """The packages a package-lock.json installs: an alias's real package, never the alias.

    Each entry's ``resolved`` URL is checked too: npm downloads it as is (npm_lock). An entry
    installed from a path, a tarball, git or GitHub is a direct reference, whatever it is
    called; one whose source cannot be read is UNCHECKED.
    """

    filenames = frozenset({"package-lock.json", "npm-shrinkwrap.json"})

    def parse(self, filename: str, text: str) -> ParsedRequirements:
        data = _json(filename, text)
        if isinstance(data, ParseIssue):
            return ParsedRequirements((), (data,))
        names: list[str] = []
        found: list[Requirement | ParseIssue] = []
        for key, entry in _lock_entries(data):
            name, version = locked_identity(key, entry)
            source = _off_registry_source(entry, version)
            if source is not None:
                found.append(self._direct(filename, name, source))
                continue
            names.append(name if isinstance(name, str) else "")
            found += [i for i in (_download_issue(filename, key, entry),) if i is not None]
        locked, other = self._locked(names, filename), ParsedRequirements.of(found)
        return ParsedRequirements(
            (*locked.requirements, *other.requirements), (*locked.issues, *other.issues)
        )

    def _direct(self, filename: str, name: object, source: str) -> Requirement | ParseIssue:
        kind = direct_kind(source)
        if kind is None:
            return ParseIssue(filename, UNKNOWN_DOWNLOAD)
        try:
            named = self._npm.name(name) if isinstance(name, str) else None
        except DomainError:
            named = None
        try:
            return DirectReference(self._npm.id, kind, redact_url(source), Source.LOCKFILE, named)
        except DomainError:
            return ParseIssue(filename, UNKNOWN_DOWNLOAD)


class PnpmLockParser(_JsParser):
    filenames = frozenset({"pnpm-lock.yaml"})

    def parse(self, filename: str, text: str) -> ParsedRequirements:
        try:
            data = yaml.safe_load(text)
        except (yaml.YAMLError, RecursionError):
            return ParsedRequirements((), (ParseIssue(filename, "invalid YAML"),))
        packages = data.get("packages") if isinstance(data, dict) else None
        keys = [str(k).lstrip("/") for k in packages] if isinstance(packages, dict) else []
        names = [k[: k.find("@", 1)] if k.find("@", 1) > 0 else k for k in keys]
        return self._locked(names, filename)


class YarnLockParser(_JsParser):
    """yarn.lock v1 and berry: entry headers look like ``"name@range", name@range:``."""

    filenames = frozenset({"yarn.lock"})

    def parse(self, filename: str, text: str) -> ParsedRequirements:
        headers = [
            line
            for line in text.splitlines()
            if line and not line[0].isspace() and line.endswith(":")
        ]
        names = [m.group("name") for h in headers if (m := _YARN_ENTRY.match(h.strip()))]
        return self._locked([n for n in names if n != "__metadata"], filename)
