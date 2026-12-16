"""Fail when a function body is longer than the project limit (section 4: about 30 lines).

Counts physical lines from the ``def`` line to the last line of the body, excluding the
docstring. Usage: ``python tools/check_function_length.py [--max N] PATH...``
"""

import argparse
import ast
import sys
from collections.abc import Iterator
from pathlib import Path

DEFAULT_MAX = 32


def _docstring_lines(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    first = node.body[0]
    if not isinstance(first, ast.Expr) or not isinstance(first.value, ast.Constant):
        return 0
    if isinstance(first.value.value, str) and first.end_lineno is not None:
        return first.end_lineno - first.lineno + 1
    return 0


def _long_functions(path: Path, limit: int) -> Iterator[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        end = node.end_lineno or node.lineno
        length = end - node.lineno + 1 - _docstring_lines(node)
        if length > limit:
            yield f"{path}:{node.lineno}: {node.name} is {length} lines (max {limit})"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max", type=int, default=DEFAULT_MAX)
    parser.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args()
    files = [f for root in args.paths for f in sorted(root.rglob("*.py"))]
    problems = [p for f in files for p in _long_functions(f, args.max)]
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
