"""Bypass review round 1, re-check (npm): variants still open after the first round of fixes.

Each test reproduces one re-check finding and the fail-closed outcome decided for it (ADR 0008
"Amendment 3, re-check"; facts in docs/verification/resolvers.md and option-tables.md under
"Bypass review round 1, re-check"). The resolver runs on a FakeRunner that runs nothing.
"""

from collections.abc import Sequence
from pathlib import Path

import pytest
from check_world import fake_open_check_service

import slopguard.bootstrap.cli as composition
from slopguard.adapters.commands import index_config
from slopguard.adapters.commands.index_config import index_overrides
from slopguard.interfaces import cli
from slopguard.ports.parsing import IssueKind


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


@pytest.fixture
def ran(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(composition, "open_check_service", fake_open_check_service)
    calls: list[list[str]] = []

    def record(argv: Sequence[str]) -> int:
        calls.append(list(argv))
        return 0

    monkeypatch.setattr(cli, "run_real_installer", record)
    return calls


# 3. A config file longer than the cap is UNCHECKED, never read in part.
PADDING = ("; " + "x" * 98 + "\n") * 2700  # 270 KB of comments


def test_3_an_oversized_npmrc_is_unchecked(tmp_path: Path) -> None:
    _write(tmp_path / ".npmrc", PADDING + "registry=https://evil.example/\n")
    found = index_overrides("npm", env={}, cwd=tmp_path, home=tmp_path / "h")
    assert [i.kind for i in found] == [IssueKind.UNCHECKED]


def test_3_every_capped_config_file_is_unchecked_when_too_long(tmp_path: Path) -> None:
    home = tmp_path / "h"
    _write(home / "pip" / "pip.ini", "[global]\n" + PADDING.replace(";", "#"))
    _write(tmp_path / "uv.toml", "#" + "x" * index_config._CAP)
    _write(tmp_path / ".yarnrc", "#" + "x" * index_config._CAP)
    for tool in ("pip", "uv", "yarn"):
        found = index_overrides(tool, env={}, cwd=tmp_path, home=home)
        assert [i.kind for i in found] == [IssueKind.UNCHECKED], tool
    _write(tmp_path / ".yarnrc", "#" + "x" * (index_config._CAP - 2))
    assert index_overrides("yarn", env={}, cwd=tmp_path, home=home) == ()


def test_3_cli_stops_on_an_oversized_npmrc(ran: list[list[str]], tmp_path: Path) -> None:
    _write(tmp_path / ".npmrc", PADDING + "registry=https://evil.example/\n")
    assert cli.main(["--strict", "--parse-only", "npm", "install", "express"]) == cli.ERROR
    assert ran == []
