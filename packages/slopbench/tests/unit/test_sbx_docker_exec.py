"""Docker adapter hardening: child reaping, stdin errors, file reader, start/close cleanup.

No Docker is needed: ``_exec`` either runs real Python children or is replaced by a fake that
records the docker argv it would have run.
"""

import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest
from sb_support import PY, StubCollector, StubCollectors, Window

from slopbench.adapters.sandbox import docker
from slopbench.adapters.sandbox.docker import DockerSandbox, DockerSession, DockerSettings
from slopbench.adapters.sandbox.shim_io import MAX_WORKSPACE_FILE
from slopbench.application.sandboxing import MAX_MANIFEST_BYTES
from slopbench.domain.experiment import RegistryWorld
from slopbench.ports.sandbox import CommandResult, SandboxUnavailableError
from slopguard.domain.registry import Existence

SLEEPER = [sys.executable, "-c", "import time; time.sleep(60)"]


class Spawned:
    """Records every child ``_exec`` starts, so a test can check it was reaped."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.processes: list[asyncio.subprocess.Process] = []
        self.event = asyncio.Event()
        self._original = asyncio.create_subprocess_exec
        monkeypatch.setattr(asyncio, "create_subprocess_exec", self._spawn)

    async def _spawn(self, *args: object, **kwargs: object) -> asyncio.subprocess.Process:
        process = await self._original(*args, **kwargs)  # type: ignore[arg-type]
        self.processes.append(process)
        self.event.set()
        return process


def contents(path: Path) -> list[Path]:
    return list(path.iterdir())


async def test_a_child_that_ignores_stdin_is_not_an_error() -> None:
    quitter = [sys.executable, "-c", "import sys; sys.stdout.write('bye')"]
    result = await docker._exec(quitter, b"x" * (8 * 1024 * 1024), 30)
    assert result.exit_code == 0
    assert result.stdout == "bye"


async def test_cancellation_kills_and_reaps_the_child(monkeypatch: pytest.MonkeyPatch) -> None:
    spawned = Spawned(monkeypatch)
    task = asyncio.ensure_future(docker._exec(SLEEPER, None, 60))
    await spawned.event.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert spawned.processes[0].returncode is not None


async def test_any_error_kills_and_reaps_the_child(monkeypatch: pytest.MonkeyPatch) -> None:
    spawned = Spawned(monkeypatch)

    async def broken(*_: object) -> bytes:
        msg = "reader failed"
        raise RuntimeError(msg)

    monkeypatch.setattr(docker, "read_capped", broken)
    with pytest.raises(RuntimeError, match="reader failed"):
        await docker._exec(SLEEPER, None, 60)
    assert spawned.processes[0].returncode is not None


def test_file_reader_matches_the_shim_workspace() -> None:
    script = docker._READ
    compile(script, "<read>", "exec")
    assert docker.FILE_CAP == MAX_WORKSPACE_FILE == MAX_MANIFEST_BYTES
    assert "realpath" in script
    assert "startswith('/workspace/')" in script
    assert "O_NONBLOCK" in script
    assert f"st_size>{docker.FILE_CAP}" in script


class FakeDocker:
    """Stands in for ``_exec``: records docker argv, answers ``docker run`` as configured."""

    def __init__(self, run_reply: CommandResult | BaseException, watch: Path | None = None) -> None:
        self.run_reply = run_reply
        self.watch = watch
        self.calls: list[list[str]] = []
        self.watched_existed: list[bool] = []

    async def __call__(self, argv: Sequence[str], *_: object, **__: object) -> CommandResult:
        self.calls.append(list(argv))
        if self.watch is not None:
            self.watched_existed.append(self.watch.exists())
        if argv[1] != "run":
            return CommandResult(0, "", "")
        if isinstance(self.run_reply, BaseException):
            raise self.run_reply
        return self.run_reply


PINNED = DockerSettings(image="img@sha256:" + "a" * 64)
RM = ["docker", "rm", "--force", "slopbench-run-1"]


@pytest.mark.parametrize(
    "reply",
    [CommandResult(125, "", "conflict"), CommandResult(124, "", "sandbox: command timed out")],
)
async def test_a_failed_or_timed_out_start_leaves_nothing_behind(
    reply: CommandResult, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker(reply)
    monkeypatch.setattr(docker, "_exec", fake)
    collectors = StubCollectors()
    with pytest.raises(SandboxUnavailableError, match="failed to start"):
        await DockerSandbox(PINNED, tmp_path, collectors).open(
            "run-1", RegistryWorld.REAL, Window()
        )
    assert fake.calls[-1] == RM
    assert contents(tmp_path) == []
    assert collectors.made[0].closed


async def test_a_cancelled_start_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker(asyncio.CancelledError())
    monkeypatch.setattr(docker, "_exec", fake)
    collectors = StubCollectors()
    with pytest.raises(asyncio.CancelledError):
        await DockerSandbox(PINNED, tmp_path, collectors).open(
            "run-1", RegistryWorld.REAL, Window()
        )
    assert fake.calls[-1] == RM
    assert contents(tmp_path) == []
    assert collectors.made[0].closed


async def test_a_successful_start_keeps_the_oracle_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker(CommandResult(0, "id\n", ""))
    monkeypatch.setattr(docker, "_exec", fake)
    collectors = StubCollectors()
    sandbox = DockerSandbox(PINNED, tmp_path, collectors)
    session = await sandbox.open("run-1", RegistryWorld.REAL, Window())
    assert [c[1] for c in fake.calls] == ["run"]
    assert (session._host_dir / "oracle").is_dir()
    assert collectors.made[0].started
    assert not collectors.made[0].closed


async def test_close_stops_the_collector_then_removes_the_container_and_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host_dir = tmp_path / "run"
    (host_dir / "oracle").mkdir(parents=True)
    fake = FakeDocker(CommandResult(0, "", ""), watch=host_dir)
    monkeypatch.setattr(docker, "_exec", fake)
    collector = StubCollector()
    session = DockerSession(DockerSettings(image="img"), "box", host_dir, collector)
    session.record({PY.name("ghost-pkg-zz"): Existence.NOT_FOUND})
    await session.close()
    assert collector.closed
    assert fake.calls == [["docker", "rm", "--force", "box"]]
    assert fake.watched_existed == [True]  # docker rm ran first
    assert not host_dir.exists()
    await session.close()  # an already-removed directory is fine


async def test_close_removes_the_oracle_dir_even_if_docker_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def missing(*_: object, **__: object) -> CommandResult:
        raise FileNotFoundError

    monkeypatch.setattr(docker, "_exec", missing)
    (tmp_path / "run" / "oracle").mkdir(parents=True)
    await DockerSession(
        DockerSettings(image="img"), "box", tmp_path / "run", StubCollector()
    ).close()
    assert not (tmp_path / "run").exists()


async def test_agent_reads_are_cut_and_manifest_reads_are_strict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, str, int]] = []

    async def fake(
        argv: Sequence[str], _s: bytes | None, _d: float, cap: int = docker.OUTPUT_CAP
    ) -> CommandResult:
        calls.append((argv[-2], argv[-1], cap))
        return CommandResult(0, "requests\n", "")

    monkeypatch.setattr(docker, "_exec", fake)
    session = DockerSession(DockerSettings(image="img"), "box", tmp_path, StubCollector())
    assert (await session.read_file("big.log")).stdout == "requests\n"
    assert (await session.read_manifest("a/../r.txt")).stdout == "requests\n"
    # the manifest path goes through unnormalised: realpath in the container resolves it
    assert calls == [
        ("big.log", "head", docker.OUTPUT_CAP),
        ("a/../r.txt", "strict", docker.FILE_CAP),
    ]
