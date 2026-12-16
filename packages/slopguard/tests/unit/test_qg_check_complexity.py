"""The strict complexity gate (tools/check_complexity.py) must see every nested block."""

import importlib.util
from collections.abc import Callable
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[4] / "tools" / "check_complexity.py"
# Ten operands in one `and` chain add nine decision points: radon CC 10.
CHAIN = " and ".join(f"v{i}" for i in range(10))


def _main() -> Callable[[list[str]], int]:
    spec = importlib.util.spec_from_file_location("check_complexity", TOOL)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    main: Callable[[list[str]], int] = module.main
    return main


def _tree(tmp_path: Path, source: str) -> Path:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "sample.py").write_text(source, encoding="utf-8")
    return tmp_path / "pkg"


NESTED_CLOSURE = f"def outer():\n    def inner(*v):\n        return {CHAIN}\n    return inner\n"
NESTED_CLASS = (
    f"class Outer:\n    class Inner:\n        def method(self, *v):\n            return {CHAIN}\n"
)
CLASS_IN_FUNCTION = (
    "def factory():\n"
    "    class Local:\n"
    f"        def method(self, *v):\n            return {CHAIN}\n"
    "    return Local\n"
)
MODULE_LAMBDA = f"check = lambda *v: {CHAIN}\n"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (NESTED_CLOSURE, "sample.py:2: outer.inner has CC 10"),
        (NESTED_CLASS, "sample.py:3: Outer.Inner.method has CC 10"),
        (CLASS_IN_FUNCTION, "sample.py:3: factory.Local.method has CC 10"),
        (MODULE_LAMBDA, "sample.py:1: <lambda> has CC 10"),
    ],
)
def test_nested_blocks_over_the_limit_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], source: str, expected: str
) -> None:
    root = _tree(tmp_path, source)
    assert _main()([str(root)]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    assert lines[0].endswith(expected)
    assert lines[0].startswith(str(root))


def test_blocks_below_the_limit_pass(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    short = " and ".join(f"v{i}" for i in range(9))  # CC 9
    root = _tree(tmp_path, f"def outer():\n    def inner(*v):\n        return {short}\n")
    assert _main()([str(root)]) == 0
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("kind", ["missing", "file", "empty"])
def test_unusable_roots_fail_loudly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    root = tmp_path / kind
    if kind == "file":
        root.write_text("x = 1\n", encoding="utf-8")
    elif kind == "empty":
        root.mkdir()
    assert _main()([str(root)]) == 2
    assert str(root) in capsys.readouterr().err


def test_no_argument_fails(capsys: pytest.CaptureFixture[str]) -> None:
    assert _main()([]) == 2
    assert "no directory given" in capsys.readouterr().err
