"""JavaScript manifests: package.json, package-lock.json, pnpm-lock.yaml and yarn.lock."""

import json
import re
from collections.abc import Iterable
from pathlib import PurePath

import yaml

from slopguard.adapters.parsing.npm_spec import parse_npm_spec
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.names import EcosystemId
from slopguard.domain.package import PackageRef, Requirement, Source
from slopguard.ports.parsing import ParsedRequirements, ParseIssue

DEPENDENCY_KEYS = (
    "dependencies",
    "devDependencies",
    "optionalDependencies",
    "peerDependencies",
)
_YARN_ENTRY = re.compile(r'^"?(?P<name>@?[^@"\s,][^@"\s,]*)@')


def _json(filename: str, text: str) -> dict[str, object] | ParseIssue:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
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


class PackageLockParser(_JsParser):
    """lockfileVersion 2/3 ``packages`` keys (``node_modules/<name>``) and v1 ``dependencies``."""

    filenames = frozenset({"package-lock.json", "npm-shrinkwrap.json"})

    def parse(self, filename: str, text: str) -> ParsedRequirements:
        data = _json(filename, text)
        if isinstance(data, ParseIssue):
            return ParsedRequirements((), (data,))
        packages = data.get("packages")
        if isinstance(packages, dict):
            names = [k.rsplit("node_modules/", 1)[1] for k in packages if "node_modules/" in k]
        else:
            deps = data.get("dependencies")
            names = list(deps) if isinstance(deps, dict) else []
        return self._locked(names, filename)


class PnpmLockParser(_JsParser):
    filenames = frozenset({"pnpm-lock.yaml"})

    def parse(self, filename: str, text: str) -> ParsedRequirements:
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError:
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
