"""JavaScript manifests: package.json, package-lock.json, pnpm-lock.yaml and yarn.lock."""

import json
import re
from collections.abc import Iterable
from pathlib import PurePath

import yaml

from slopguard.adapters.parsing.npm_lock import (
    REGISTRY_HOSTS,
    host,
    locked_identity,
    tarball_mismatch,
)
from slopguard.adapters.parsing.npm_spec import parse_npm_spec
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.names import EcosystemId
from slopguard.domain.package import PackageRef, Requirement, Source
from slopguard.ports.parsing import IssueKind, ParsedRequirements, ParseIssue

DEPENDENCY_KEYS = (
    "dependencies",
    "devDependencies",
    "optionalDependencies",
    "peerDependencies",
)
_YARN_ENTRY = re.compile(r'^"?(?P<name>@?[^@"\s,][^@"\s,]*)@')
SWAPPED_TARBALL = "lockfile entry downloads a registry tarball other than the package it names"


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
    filenames = frozenset({"package.json"})

    def parse(self, filename: str, text: str) -> ParsedRequirements:
        data = _json(filename, text)
        if isinstance(data, ParseIssue):
            return ParsedRequirements((), (data,))
        pairs = [
            (name, spec)
            for key in DEPENDENCY_KEYS
            if isinstance(section := data.get(key), dict)
            for name, spec in section.items()
            if isinstance(spec, str)
        ]
        return ParsedRequirements.of(
            parse_npm_spec(
                f"{name}@{spec}" if spec else name, Source.MANIFEST, self._npm, self._pypi, filename
            )
            for name, spec in pairs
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
    if where in {"", "file", *REGISTRY_HOSTS} or entry.get("link") is True:
        return None
    return ParseIssue(filename, f"lockfile downloads from {where}", IssueKind.SOURCE)


class PackageLockParser(_JsParser):
    """The packages a package-lock.json installs: an alias's real package, never the alias.

    Each entry's ``resolved`` URL is checked too: npm downloads it as is (npm_lock).
    """

    filenames = frozenset({"package-lock.json", "npm-shrinkwrap.json"})

    def parse(self, filename: str, text: str) -> ParsedRequirements:
        data = _json(filename, text)
        if isinstance(data, ParseIssue):
            return ParsedRequirements((), (data,))
        entries = _lock_entries(data)
        names = [locked_identity(k, v)[0] for k, v in entries]
        locked = self._locked([n if isinstance(n, str) else "" for n in names], filename)
        issues = [i for k, v in entries if (i := _download_issue(filename, k, v)) is not None]
        return ParsedRequirements(locked.requirements, (*locked.issues, *issues))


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
