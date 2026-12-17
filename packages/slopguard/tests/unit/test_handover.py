"""The real installer is never started through cmd.exe with interpretable arguments."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from slopguard.adapters.commands.handover import handover
from slopguard.interfaces import cli

INJECTION = "--cache=zz&echo injected"


def _npm_install(root: Path) -> dict[str, str]:
    """Lay out a Windows-style npm install: npm.cmd next to node_modules/npm/bin/*-cli.js."""
    bin_dir = root / "node_modules" / "npm" / "bin"
    bin_dir.mkdir(parents=True)
    for script in ("npm-cli.js", "npx-cli.js"):
        (bin_dir / script).write_text("", encoding="utf-8")
    return {
        "npm": str(root / "npm.cmd"),
        "npx": str(root / "npx.cmd"),
        "node": str(root / "node.exe"),
        "yarn": str(root / "yarn.cmd"),
        "pip": str(root / "pip.exe"),
    }


def test_posix_and_exe_programs_get_the_argv_unchanged(tmp_path: Path) -> None:
    found = _npm_install(tmp_path)
    assert handover(["npm", "i", INJECTION], found.get, windows=False).argv == (
        found["npm"],
        "i",
        INJECTION,
    )
    assert handover(["pip", "install", "x"], found.get, windows=True).argv == (
        found["pip"],
        "install",
        "x",
    )


@pytest.mark.parametrize("tool", ["npm", "npx"])
def test_windows_npm_and_npx_run_through_node_not_cmd(tmp_path: Path, tool: str) -> None:
    found = _npm_install(tmp_path)
    plan = handover([tool, "install", "left-pad@^1.3.0", INJECTION], found.get, windows=True)
    script = tmp_path / "node_modules" / "npm" / "bin" / f"{tool}-cli.js"
    assert plan.argv == (found["node"], str(script), "install", "left-pad@^1.3.0", INJECTION)
    assert not plan.refusal


def test_other_batch_files_refuse_cmd_metacharacters(tmp_path: Path) -> None:
    found = _npm_install(tmp_path)
    for arg in (INJECTION, "x|y", "a>b", "%PATH%", "x@^1", 'say"hi', "x\ny"):
        plan = handover(["yarn", "add", arg], found.get, windows=True)
        assert plan.argv == ()
        assert "cmd.exe" in plan.refusal
    assert handover(["yarn", "add", "left-pad"], found.get, windows=True).argv == (
        found["yarn"],
        "add",
        "left-pad",
    )


def test_npm_cmd_without_its_scripts_falls_back_to_refusing(tmp_path: Path) -> None:
    found = {"npm": str(tmp_path / "npm.cmd"), "node": str(tmp_path / "node.exe")}
    assert handover(["npm", "i", INJECTION], found.get, windows=True).refusal
    assert handover(["npm", "i", "left-pad"], found.get, windows=True).argv == (
        found["npm"],
        "i",
        "left-pad",
    )


def test_missing_program_is_refused() -> None:
    assert "not found" in handover(["pnpm", "add", "x"], lambda _: None, windows=True).refusal


def test_cli_never_starts_a_refused_handover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    found = _npm_install(tmp_path)
    monkeypatch.setattr(shutil, "which", found.get)
    monkeypatch.setattr(os, "name", "nt")
    started: list[object] = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **_: started.append(a))
    assert cli.run_real_installer(["yarn", "add", "left-pad", INJECTION]) == cli.ERROR
    assert started == []
    assert "cmd.exe" in capsys.readouterr().err
