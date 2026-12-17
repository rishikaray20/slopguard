"""Bypass review round 1, re-check (pip and uv group): variants the first fixes left open.

1. ``uv -r x.pyw`` is a PEP 723 script for uv; 2. uv configuration the resolver never sees
(``uv pip compile --no-config``); 3. ``UV_NO_BINARY`` / ``UV_NO_BINARY_PACKAGE``; 4. direct
references stay unresolved when resolver mode is skipped (ADR 0008 amendment 3, re-check).
"""

from collections.abc import Sequence
from pathlib import Path

import pytest
from check_world import fake_open_check_service

import slopguard.bootstrap.cli as composition
from slopguard.adapters.commands.pip_command import PipCommandParser
from slopguard.domain.ecosystem import PyPIEcosystem
from slopguard.interfaces import cli

PY = PyPIEcosystem()
SCRIPT = '# /// script\n# dependencies = ["evil-pkg"]\n# ///\n'


@pytest.fixture
def wrapper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Set up a project over the fake registry world; return the installer calls made."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(composition, "open_check_service", fake_open_check_service)
    ran: list[list[str]] = []

    def record(argv: Sequence[str]) -> int:
        ran.append(list(argv))
        return 0

    monkeypatch.setattr(cli, "run_real_installer", record)
    return ran


# Item 1: uv reads "-r x.pyw" (any case) as a PEP 723 script, like "-r x.py".


@pytest.mark.parametrize("name", ["s.pyw", "S.PYW", "s.Py"])
@pytest.mark.parametrize("verb", [["pip", "install"], ["add"]])
def test_uv_reads_a_pyw_requirement_file_as_a_script_so_it_is_unchecked(
    name: str, verb: list[str], wrapper: list[list[str]]
) -> None:
    Path(name).write_text(SCRIPT + "requests\n", encoding="utf-8")
    argv = ["uv", *verb, "-r", name, *(["requests"] if verb == ["add"] else [])]
    request = PipCommandParser(PY).parse(argv)
    assert request is not None
    assert name not in request.requirement_files
    assert cli.main(argv) == cli.ERROR
    assert wrapper == []


def test_pip_still_reads_a_pyw_file_as_requirements(wrapper: list[list[str]]) -> None:
    Path("s.pyw").write_text(SCRIPT + "requests\n", encoding="utf-8")
    assert cli.main(["pip", "install", "-r", "s.pyw"]) == 0
    assert len(wrapper) == 1


@pytest.mark.parametrize("name", ["s.pyi", "s.pyz", "s.ipynb", "foo.cfg", "environment.yaml"])
def test_uv_reads_other_suffixes_as_requirements_files(name: str, wrapper: list[list[str]]) -> None:
    """Probe P-R1b-2: these names are requirements files for uv, so their names are checked."""
    Path(name).write_text("evil-pkg\n", encoding="utf-8")
    assert cli.main(["uv", "pip", "install", "-r", name]) == cli.BLOCK
    assert wrapper == []
