"""Cyclomatic complexity gate: every function, method and lambda must stay below 10 (section 4).

xenon's rank thresholds cannot express "< 10" (rank B allows 10), so this scores each block
with radon's ComplexityVisitor directly. It walks the whole syntax tree, so closures, methods
of nested classes, classes defined inside functions and lambdas are all checked; radon's
top-level block list (``cc_visit``) misses most of these. Classes themselves are not scored:
radon's class figure is an aggregate of its methods, which are checked one by one.

The scope (decided for section 4) is the source, the tests and ``tools/``.
Usage: ``python tools/check_complexity.py DIR...``. It fails when no directory is given, when
an argument is not a directory, or when a directory holds no ``.py`` file, so a mistyped path
cannot turn the gate into a no-op.
"""

import ast
import sys
from collections.abc import Iterator
from pathlib import Path

from radon.visitors import ComplexityVisitor

LIMIT = 10

type Scored = tuple[str, int, int]  # qualified name, line, complexity


def _function_complexity(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    # radon scores a function's body without its closures; they are scored on their own.
    visitor = ComplexityVisitor.from_ast(node)
    return int(visitor.functions[0].complexity)


def _lambda_complexity(node: ast.Lambda) -> int:
    return int(ComplexityVisitor.from_ast(node.body).complexity)


def _scored(node: ast.AST, prefix: str) -> Iterator[Scored]:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
            name = prefix + child.name
            yield name, child.lineno, _function_complexity(child)
            yield from _scored(child, f"{name}.")
        elif isinstance(child, ast.ClassDef):
            yield from _scored(child, f"{prefix}{child.name}.")
        elif isinstance(child, ast.Lambda):
            yield f"{prefix}<lambda>", child.lineno, _lambda_complexity(child)
            yield from _scored(child, f"{prefix}<lambda>.")
        else:
            yield from _scored(child, prefix)


def _failures(path: Path) -> Iterator[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for name, line, complexity in _scored(tree, ""):
        if complexity >= LIMIT:
            yield f"{path}:{line}: {name} has CC {complexity}"


def _sources(roots: list[str]) -> list[Path] | str:
    """Every .py file under the roots, or an error message."""
    if not roots:
        return "usage: check_complexity.py DIR... (no directory given)"
    paths: list[Path] = []
    for root in map(Path, roots):
        if not root.is_dir():
            return f"check_complexity: {root} is not a directory"
        found = sorted(root.rglob("*.py"))
        if not found:
            return f"check_complexity: no .py files under {root}"
        paths.extend(found)
    return paths


def main(roots: list[str]) -> int:
    sources = _sources(roots)
    if isinstance(sources, str):
        sys.stderr.write(f"{sources}\n")
        return 2
    failures = [failure for path in sources for failure in _failures(path)]
    sys.stdout.write("".join(f"{line}\n" for line in failures))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
