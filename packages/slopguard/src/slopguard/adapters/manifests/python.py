"""Python manifests: requirements files, pyproject.toml, uv.lock and poetry.lock."""

import re
import tomllib
from collections.abc import Iterator
from pathlib import PurePath

from slopguard.adapters.parsing.pep508 import parse_requirement
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.names import EcosystemId
from slopguard.domain.package import PackageRef, Requirement, Source
from slopguard.ports.parsing import ParsedRequirements, ParseIssue

_REQUIREMENTS = re.compile(r"^(?:.*requirements.*\.(?:txt|in)|constraints.*\.txt)$", re.IGNORECASE)
_OPTION_LINE = re.compile(r"^-{1,2}[A-Za-z]")
_EDITABLE = re.compile(r"^(?:-e|--editable)[ =]\s*(?P<target>.+)$")


def _logical_lines(text: str) -> Iterator[tuple[int, str]]:
    buffer, start = "", 0
    for number, raw in enumerate(text.splitlines(), 1):
        line = re.sub(r"(^|\s)#.*$", "", raw).rstrip()
        if not buffer:
            start = number
        if line.endswith("\\"):
            buffer += line[:-1] + " "
            continue
        joined = (buffer + line).strip()
        buffer = ""
        if joined:
            yield start, joined


class RequirementsParser:
    def __init__(self, pypi: Ecosystem) -> None:
        self._pypi = pypi

    @property
    def ecosystem(self) -> EcosystemId:
        return self._pypi.id

    def handles(self, filename: str) -> bool:
        path = PurePath(filename)
        in_requirements_dir = path.parent.name.lower() == "requirements"
        return bool(_REQUIREMENTS.fullmatch(path.name)) or (
            in_requirements_dir and path.suffix.lower() in {".txt", ".in"}
        )

    def parse(self, filename: str, text: str) -> ParsedRequirements:
        return ParsedRequirements.of(self._lines(filename, text))

    def _lines(self, filename: str, text: str) -> Iterator[Requirement | ParseIssue]:
        for number, line in _logical_lines(text):
            location = f"{filename}:{number}"
            if editable := _EDITABLE.match(line):
                yield parse_requirement(
                    editable.group("target"), Source.MANIFEST, self._pypi, location
                )
            elif _OPTION_LINE.match(line):
                yield ParseIssue(location, "option line not followed (nested files, index options)")
            else:
                requirement = line.split(" --hash", 1)[0].split(" -", 1)[0]
                yield parse_requirement(requirement, Source.MANIFEST, self._pypi, location)


def _toml(filename: str, text: str) -> dict[str, object] | ParseIssue:
    try:
        return tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError):
        return ParseIssue(filename, "invalid TOML")


def _strings(value: object) -> list[str]:
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    return []


def _section(data: dict[str, object], *path: str) -> object:
    current: object = data
    for key in path:
        current = current.get(key) if isinstance(current, dict) else None
    return current


class PyprojectParser:
    """PEP 621 dependencies, optional dependencies, PEP 735 groups and Poetry tables."""

    def __init__(self, pypi: Ecosystem) -> None:
        self._pypi = pypi

    @property
    def ecosystem(self) -> EcosystemId:
        return self._pypi.id

    def handles(self, filename: str) -> bool:
        return PurePath(filename).name == "pyproject.toml"

    def parse(self, filename: str, text: str) -> ParsedRequirements:
        data = _toml(filename, text)
        if isinstance(data, ParseIssue):
            return ParsedRequirements((), (data,))
        specs = [
            *_strings(_section(data, "project", "dependencies")),
            *_strings(_section(data, "project", "optional-dependencies")),
            *_strings(_section(data, "dependency-groups")),
            *_strings(_section(data, "tool", "uv", "dev-dependencies")),
            *_strings(_section(data, "build-system", "requires")),  # fetched to build it
        ]
        poetry = _section(data, "tool", "poetry", "dependencies")
        names = [k for k in poetry if k != "python"] if isinstance(poetry, dict) else []
        items = [parse_requirement(s, Source.MANIFEST, self._pypi, filename) for s in specs + names]
        return ParsedRequirements.of(items)


def _from_registry(package: dict[str, object]) -> bool:
    """Skip the project itself and path/git sources in uv.lock (poetry.lock has no source)."""
    source = package.get("source")
    return not isinstance(source, dict) or "registry" in source


class PythonLockParser:
    """uv.lock and poetry.lock: ``[[package]]`` tables with a ``name``."""

    def __init__(self, pypi: Ecosystem) -> None:
        self._pypi = pypi

    @property
    def ecosystem(self) -> EcosystemId:
        return self._pypi.id

    def handles(self, filename: str) -> bool:
        return PurePath(filename).name in {"uv.lock", "poetry.lock"}

    def parse(self, filename: str, text: str) -> ParsedRequirements:
        data = _toml(filename, text)
        if isinstance(data, ParseIssue):
            return ParsedRequirements((), (data,))
        raw = data.get("package", [])
        packages = [p for p in raw if isinstance(p, dict)] if isinstance(raw, list) else []
        names = [
            p["name"] for p in packages if isinstance(p.get("name"), str) and _from_registry(p)
        ]
        return ParsedRequirements.of(self._ref(name, filename) for name in dict.fromkeys(names))

    def _ref(self, name: str, filename: str) -> Requirement | ParseIssue:
        if not self._pypi.is_valid(name):
            return ParseIssue(filename, "invalid package name in lockfile")
        return PackageRef(self._pypi.name(name), None, Source.LOCKFILE)
