"""Section 2 rule 3, checked over the source tree rather than trusted to review.

Ruff's flake8-bandit rules catch most of these too; this test also covers imports (pickle,
archive modules) and stays in force even if a rule is ignored locally.
"""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
SOURCES = sorted((ROOT / "packages").glob("*/src/**/*.py"))
FORBIDDEN_MODULES = frozenset(
    {"pickle", "cPickle", "dill", "marshal", "shelve", "tarfile", "zipfile"}
)
FORBIDDEN_CALLS = frozenset({"eval", "exec", "compile", "__import__"})
UNSAFE_YAML = frozenset({"load", "load_all", "unsafe_load", "full_load"})


def _imports(tree: ast.AST) -> Iterator[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module.split(".")[0]


def _unsafe_yaml(func: ast.expr) -> str | None:
    if (
        isinstance(func, ast.Attribute)
        and func.attr in UNSAFE_YAML
        and isinstance(func.value, ast.Name)
        and func.value.id == "yaml"
    ):
        return f"yaml.{func.attr}"
    return None


def _enables_shell(keyword: ast.keyword) -> bool:
    return keyword.arg == "shell" and not (
        isinstance(keyword.value, ast.Constant) and keyword.value.value is False
    )


def _call_violations(node: ast.Call) -> Iterator[str]:
    func = node.func
    if isinstance(func, ast.Name) and func.id in FORBIDDEN_CALLS:
        yield f"{func.id}() on line {node.lineno}"
    yaml_call = _unsafe_yaml(func)
    if yaml_call is not None:
        yield f"{yaml_call} on line {node.lineno}"
    yield from (f"shell= on line {node.lineno}" for k in node.keywords if _enables_shell(k))


def _violations(tree: ast.AST) -> Iterator[str]:
    yield from (f"import {m}" for m in _imports(tree) if m in FORBIDDEN_MODULES)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            yield from _call_violations(node)


def test_the_scan_sees_both_packages() -> None:
    packages = {path.relative_to(ROOT / "packages").parts[0] for path in SOURCES}
    assert packages == {"slopguard", "slopbench"}


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_no_forbidden_constructs(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    assert list(_violations(tree)) == []


def test_the_scan_catches_each_construct() -> None:
    source = (
        "import pickle\nfrom tarfile import open\nimport yaml\neval('1')\n"
        "yaml.load(s)\nsubprocess.run(x, shell=True)\n"
    )
    assert len(list(_violations(ast.parse(source)))) == 5
