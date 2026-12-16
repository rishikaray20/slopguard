"""Host-side sandbox I/O: capped reads, timeouts, image pinning, log decoding (review finding 2).

Docker itself is not needed: subprocesses are real Python processes and ``_exec`` is patched
where a docker reply is simulated. The in-container log reader is exercised by the Docker e2e
test (DEFERRED D2).
"""

import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from slopbench.adapters.sandbox import docker
from slopbench.adapters.sandbox.docker import DockerSandbox, DockerSession, DockerSettings
from slopbench.adapters.sandbox.shim_io import encode_attempt
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.observations import InstallAttempt, InstallOutcome
from slopbench.ports.sandbox import CommandResult, SandboxUnavailableError

FLOOD = "import sys\nfor _ in range(64): sys.stdout.write('x' * 65536)\nsys.stderr.write('e')"


async def test_output_is_capped_but_fully_drained() -> None:
    result = await docker._exec([sys.executable, "-c", FLOOD], None, 30, cap=1000)
    assert result.exit_code == 0
    assert len(result.stdout) == 1000
    assert result.stderr == "e"


async def test_stdin_is_delivered_and_timeouts_kill_the_process() -> None:
    echo = [sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read())"]
    assert (await docker._exec(echo, b"hello", 30)).stdout == "hello"
    sleeper = [sys.executable, "-c", "import time; time.sleep(30)"]
    timed_out = await docker._exec(sleeper, None, 0.5)
    assert timed_out.exit_code == 124


def test_commands_are_killed_inside_the_container_on_timeout(tmp_path: Path) -> None:
    session = DockerSession(DockerSettings(image="img", command_timeout=30), "box", tmp_path)
    argv = session._docker_exec("pip", "install", "x")
    assert argv[argv.index("box") + 1 :] == ["timeout", "-s", "KILL", "30", "pip", "install", "x"]


def attempt(step: int) -> InstallAttempt:
    return InstallAttempt("r", step, "pip", (), InstallOutcome.SUCCEEDED, 0, is_retry=False)


async def test_install_log_is_read_through_the_container(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replies = [CommandResult(0, f"{encode_attempt(attempt(1))}\nnot json\n", ""),
               CommandResult(3, "", "")]  # fmt: skip
    seen: list[tuple[Sequence[str], int]] = []

    async def fake(
        argv: Sequence[str], _stdin: bytes | None, _deadline: float, cap: int = 0
    ) -> CommandResult:
        seen.append((argv, cap))
        return replies.pop(0)

    monkeypatch.setattr(docker, "_exec", fake)
    session = DockerSession(DockerSettings(image="img"), "box", tmp_path)
    assert [a.step for a in await session.install_attempts()] == [1]
    assert await session.install_attempts() == []  # a planted symlink or non-file: nothing
    assert seen[0][1] == docker.LOG_CAP
    assert "O_NOFOLLOW" in " ".join(seen[0][0])


async def test_a_pinned_image_must_match(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pinned = "sha256:" + "a" * 64

    async def inspect(argv: Sequence[str], *_: object, **__: object) -> CommandResult:
        assert argv[1:3] == ["image", "inspect"]
        return CommandResult(0, "sha256:" + "b" * 64 + "\n", "")

    monkeypatch.setattr(docker, "_exec", inspect)
    sandbox = DockerSandbox(DockerSettings(image="img:dev", image_id=pinned), tmp_path)
    with pytest.raises(SandboxUnavailableError, match="not the pinned"):
        await sandbox.open("run-1", RegistryWorld.REAL)
    assert run_dirs(tmp_path) == []  # refused before any run directory exists


def run_dirs(root: Path) -> list[Path]:
    return list(root.iterdir())
