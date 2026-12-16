import json

import pytest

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
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.names import NPM, PYPI
from slopguard.domain.package import DirectReference, PackageRef, Source
from slopguard.ports.parsing import ManifestParser, ParsedRequirements

PY, JS = PyPIEcosystem(), NpmEcosystem()


def refs(parsed: ParsedRequirements) -> list[str]:
    return [r.name.value for r in parsed.requirements if isinstance(r, PackageRef)]


REQUIREMENTS = """\
# comment
requests[socks]>=2.0  # trailing comment
numpy==2.1 \\
    --hash=sha256:abc
-r other.txt
--index-url https://mirror.example/simple
-e git+https://host/r.git#egg=editable_pkg
flask ; python_version >= "3.8"
not a valid requirement!!
"""


def test_requirements_txt() -> None:
    parser = RequirementsParser(PY)
    assert parser.handles("requirements-dev.txt")
    assert parser.handles("dev/requirements.in")
    assert not parser.handles("setup.py")
    parsed = parser.parse("requirements.txt", REQUIREMENTS)
    assert refs(parsed) == ["requests", "numpy", "flask"]
    assert sum(isinstance(r, DirectReference) for r in parsed.requirements) == 1
    assert len(parsed.issues) == 3
    assert parsed.issues[0].location == "requirements.txt:5"
    assert all(r.source is Source.MANIFEST for r in parsed.requirements)


PYPROJECT = """
[project]
dependencies = ["httpx>=0.28", "Rich"]
[project.optional-dependencies]
dev = ["pytest"]
[dependency-groups]
lint = ["ruff"]
[tool.poetry.dependencies]
python = "^3.12"
django = "^5"
"""


def test_pyproject() -> None:
    parser = PyprojectParser(PY)
    assert refs(parser.parse("pyproject.toml", PYPROJECT)) == [
        "httpx",
        "rich",
        "pytest",
        "ruff",
        "django",
    ]
    assert parser.parse("pyproject.toml", "not = [toml").issues


def test_python_lockfiles() -> None:
    lock = """
[[package]]
name = "myproj"
source = { editable = "." }
[[package]]
name = "Requests"
source = { registry = "https://pypi.org/simple" }
[[package]]
name = "idna"
"""
    parser = PythonLockParser(PY)
    assert parser.handles("uv.lock")
    assert parser.handles("poetry.lock")
    parsed = parser.parse("uv.lock", lock)
    assert refs(parsed) == ["requests", "idna"]
    assert all(r.source is Source.LOCKFILE for r in parsed.requirements)
    assert parser.parse("uv.lock", "[[package]]\nname = '../evil'\n").issues
    assert parser.parse("uv.lock", "[").issues


def test_package_json() -> None:
    manifest = {
        "dependencies": {"react": "^18", "alias": "npm:real-pkg@1", "gitdep": "github:u/r"},
        "devDependencies": {"@types/node": "*", "local": "file:../x"},
        "peerDependencies": {"bad name": "1"},
        "scripts": {"postinstall": "evil"},
    }
    parsed = PackageJsonParser(JS, PY).parse("package.json", json.dumps(manifest))
    assert refs(parsed) == ["react", "real-pkg", "@types/node"]
    assert sum(isinstance(r, DirectReference) for r in parsed.requirements) == 2
    assert len(parsed.issues) == 1
    assert PackageJsonParser(JS, PY).parse("package.json", "[1]").issues
    assert PackageJsonParser(JS, PY).parse("package.json", "{").issues


def test_package_lock_versions() -> None:
    v3: dict[str, object] = {
        "packages": {"": {}, "node_modules/a": {}, "node_modules/b/node_modules/@s/c": {}}
    }
    v1: dict[str, object] = {"dependencies": {"left-pad": {}}}
    parser = PackageLockParser(JS, PY)
    assert refs(parser.parse("package-lock.json", json.dumps(v3))) == ["a", "@s/c"]
    assert refs(parser.parse("package-lock.json", json.dumps(v1))) == ["left-pad"]
    assert refs(parser.parse("package-lock.json", json.dumps({}))) == []


def test_pnpm_and_yarn_locks() -> None:
    pnpm = (
        "lockfileVersion: '9.0'\npackages:\n  /left-pad@1.3.0: {}\n"
        "  '@scope/pkg@2.0.0': {}\n  plain: {}\n"
    )
    assert refs(PnpmLockParser(JS, PY).parse("pnpm-lock.yaml", pnpm)) == [
        "left-pad",
        "@scope/pkg",
        "plain",
    ]
    assert PnpmLockParser(JS, PY).parse("pnpm-lock.yaml", "a: [").issues
    yarn = (
        '# yarn lockfile v1\n\n"@babel/core@^7.0.0", "@babel/core@^7.1.0":\n  version "7.1.0"\n\n'
        'left-pad@^1.3.0:\n  version "1.3.0"\n\n__metadata:\n  version: 6\n'
    )
    assert refs(YarnLockParser(JS, PY).parse("yarn.lock", yarn)) == ["@babel/core", "left-pad"]


@pytest.mark.parametrize(
    ("parser", "ecosystem"),
    [
        (RequirementsParser(PY), PYPI),
        (PyprojectParser(PY), PYPI),
        (PythonLockParser(PY), PYPI),
        (PackageJsonParser(JS, PY), NPM),
        (PackageLockParser(JS, PY), NPM),
        (PnpmLockParser(JS, PY), NPM),
        (YarnLockParser(JS, PY), NPM),
    ],
)
def test_manifest_parser_contract(parser: ManifestParser, ecosystem: object) -> None:
    assert parser.ecosystem == ecosystem
    empty = parser.parse("x", "")
    assert isinstance(empty, ParsedRequirements)
    assert empty.requirements == ()
