"""The install wrapper fails closed for commands it cannot check (review finding 3)."""

from collections.abc import Sequence

import pytest

from slopguard.adapters.commands.passthrough import is_known_safe
from slopguard.interfaces import cli


def recorder(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Replace the real installer; return the list of argv it was asked to run."""
    ran: list[list[str]] = []

    def fake(argv: Sequence[str]) -> int:
        ran.append(list(argv))
        return 0

    monkeypatch.setattr(cli, "run_real_installer", fake)
    return ran


UNMODELLED_INSTALLS = [
    ["pip", "download", "x"],
    ["pip", "wheel", "x"],
    ["npm", "init", "x"],
    ["npm", "create", "x"],
    ["npm", "update", "x"],
    ["npm", "install-test", "x"],
    ["npm", "audit", "fix"],
    ["yarn", "create", "x"],
    ["yarn", "global", "add", "x"],
    ["pnpm", "create", "x"],
    ["uv", "tool", "install", "x"],
    ["uv", "run", "--with", "x", "python"],
    ["uv", "pip", "sync", "r.txt"],
    ["uv", "sync"],
    ["npm", "--prefix", "p", "install", "x"],  # global options before the verb: not modelled
]
SAFE = [
    ["pip"],
    ["pip", "list"],
    ["pip3", "show", "requests"],
    ["pip", "--version"],
    ["npm", "ls"],
    ["npm", "run", "build"],
    ["yarn", "why", "react"],
    ["pnpm", "-v"],
    ["uv", "pip", "freeze"],
    ["uv", "--version"],
]


@pytest.mark.parametrize("argv", UNMODELLED_INSTALLS, ids=" ".join)
def test_unmodelled_install_paths_are_refused(
    argv: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert not is_known_safe(argv)
    ran = recorder(monkeypatch)
    assert cli.main(argv) == cli.ERROR
    assert ran == []
    assert "was not run" in capsys.readouterr().err


@pytest.mark.parametrize("argv", SAFE, ids=" ".join)
def test_commands_that_fetch_nothing_are_handed_over(
    argv: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert is_known_safe(argv)
    ran = recorder(monkeypatch)
    assert cli.main(argv) == 0
    assert ran == [argv]


def test_global_options_still_apply_before_a_wrapped_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    ran = recorder(monkeypatch)
    assert cli.main(["--offline", "--policy=p.yaml", "--strict", "pip", "--version"]) == 0
    assert ran == [["pip", "--version"]]
    assert cli.main(["--policy", "p.yaml", "npm", "ls", "--all"]) == 0
    assert ran[-1] == ["npm", "ls", "--all"]


def test_nothing_is_safe_without_a_command() -> None:
    assert not is_known_safe([])
    assert not is_known_safe(["npm"])
    assert not is_known_safe(["cargo", "build"])
