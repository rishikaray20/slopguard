"""Every parser is total (never raises on hostile input) and round-trips valid names."""

import json

from hypothesis import given, settings
from hypothesis import strategies as st

from slopguard.adapters.commands.npm_command import NpmCommandParser
from slopguard.adapters.commands.pip_command import PipCommandParser
from slopguard.adapters.manifests.javascript import (
    PackageJsonParser,
    PackageLockParser,
    PnpmLockParser,
    YarnLockParser,
)
from slopguard.adapters.manifests.python import (
    PyprojectParser,
    PythonLockParser,
    RequirementsParser,
)
from slopguard.adapters.parsing.npm_spec import parse_npm_spec
from slopguard.adapters.parsing.pep508 import parse_requirement
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.package import PackageRef, Source
from slopguard.domain.text import has_unsafe_characters
from slopguard.ports.parsing import ManifestParser

PY, JS = PyPIEcosystem(), NpmEcosystem()
PARSERS: list[ManifestParser] = [
    RequirementsParser(PY),
    PyprojectParser(PY),
    PythonLockParser(PY),
    PackageJsonParser(JS, PY),
    PackageLockParser(JS, PY),
    PnpmLockParser(JS, PY),
    YarnLockParser(JS, PY),
]
pypi_names = st.from_regex(r"\A[A-Za-z0-9](?:[A-Za-z0-9._-]{0,30}[A-Za-z0-9])?\Z")
npm_names = st.from_regex(r"\A(?:@[a-z0-9-][a-z0-9._-]{0,15}/)?[a-z0-9-][a-z0-9._-]{0,20}\Z")
versions = st.from_regex(r"\A[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\Z")


@settings(max_examples=150)
@given(st.text(max_size=400))
def test_manifest_parsers_never_raise(text: str) -> None:
    for parser in PARSERS:
        parsed = parser.parse("fuzz", text)
        for requirement in parsed.requirements:
            if isinstance(requirement, PackageRef):
                assert not has_unsafe_characters(requirement.name.value)


@settings(max_examples=150)
@given(st.lists(st.text(max_size=40), max_size=8))
def test_command_parsers_never_raise(args: list[str]) -> None:
    for tool in (["pip", "install"], ["npm", "install"], ["npx"], ["uv", "add"], ["pnpm", "add"]):
        PipCommandParser(PY).parse([*tool, *args])
        NpmCommandParser(JS, PY).parse([*tool, *args])


@given(pypi_names, versions)
def test_pep508_round_trips_names(name: str, version: str) -> None:
    parsed = parse_requirement(f"{name}=={version}", Source.MANIFEST, PY)
    assert isinstance(parsed, PackageRef)
    assert parsed.name == PY.name(name)
    assert str(parsed.spec) == f"=={version}"


@given(npm_names, versions)
def test_npm_spec_round_trips_names(name: str, version: str) -> None:
    parsed = parse_npm_spec(f"{name}@{version}", Source.MANIFEST, JS, PY)
    assert isinstance(parsed, PackageRef)
    assert parsed.name.value == name


@given(st.dictionaries(npm_names, versions, max_size=10))
def test_package_json_extracts_every_dependency(deps: dict[str, str]) -> None:
    parsed = PackageJsonParser(JS, PY).parse("package.json", json.dumps({"dependencies": deps}))
    assert {r.name.value for r in parsed.requirements if isinstance(r, PackageRef)} == set(deps)


@given(st.lists(pypi_names, max_size=10))
def test_requirements_txt_extracts_every_line(names: list[str]) -> None:
    parsed = RequirementsParser(PY).parse("requirements.txt", "\n".join(names))
    assert [r.name for r in parsed.requirements if isinstance(r, PackageRef)] == [
        PY.name(n) for n in names
    ]
