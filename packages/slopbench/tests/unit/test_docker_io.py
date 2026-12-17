"""Host-side sandbox I/O: capped reads, timeouts, image pinning, the reaper, every run flag.

Docker itself is not needed: subprocesses are real Python processes and ``_exec`` is patched
where a docker reply is simulated. The live container checks are in the Docker e2e test
(DEFERRED D2).
"""

import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sb_support import StubCollector, StubCollectors, Window

from slopbench.adapters.sandbox import docker, event_collector
from slopbench.adapters.sandbox.docker import DockerSandbox, DockerSession, DockerSettings
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.integrity import ReceivedEvent
from slopbench.ports.sandbox import CommandResult, SandboxUnavailableError

FLOOD = "import sys\nfor _ in range(64): sys.stdout.write('x' * 65536)\nsys.stderr.write('e')"
PINNED = DockerSettings(image="img@sha256:" + "a" * 64)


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


def session(tmp_path: Path, collector: StubCollector | None = None) -> DockerSession:
    settings = DockerSettings(image="img", command_timeout=30)
    return DockerSession(settings, "box", tmp_path, collector or StubCollector())


def test_commands_are_killed_inside_the_container_on_timeout(tmp_path: Path) -> None:
    argv = session(tmp_path)._docker_exec("pip", "install", "x")
    assert argv[argv.index("box") + 1 :] == ["timeout", "-s", "KILL", "30", "pip", "install", "x"]


class Recorder:
    """Stands in for ``_exec`` and keeps the docker argv of every call."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def __call__(self, argv: Sequence[str], *_: object, **__: object) -> CommandResult:
        self.calls.append(list(argv))
        return CommandResult(0, "ok", "")


async def test_every_command_is_followed_by_the_reaper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = Recorder()
    monkeypatch.setattr(docker, "_exec", fake)
    assert (await session(tmp_path).run(["python", "app.py"])).stdout == "ok"
    command, reaper = fake.calls
    assert command[-2:] == ["python", "app.py"]
    assert reaper[:3] == ["docker", "exec", "box"]
    assert "timeout" not in reaper  # kill(-1) would also kill a timeout wrapper
    assert reaper[3:6] == ["python", "-P", "-c"]
    assert "os.kill(-1,signal.SIGKILL)" in reaper[6]
    compile(reaper[6], "<reap>", "exec")


@pytest.mark.parametrize(
    ("argv", "safe"),
    [
        (["python", "-m", "pip", "install", "x"], True),
        (["python3", "-m", "pip", "install", "x"], True),
        (["python", "app.py"], False),  # PYTHONSAFEPATH would hide app.py's sibling modules
        (["python", "-m", "pytest"], False),
        (["pip", "install", "x"], False),  # the wrapper already runs the shim with -P
    ],
)
async def test_python_dash_m_pip_runs_with_a_safe_path(
    argv: list[str], *, safe: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = Recorder()
    monkeypatch.setattr(docker, "_exec", fake)
    await session(tmp_path).run(argv)
    command = fake.calls[0]
    assert ("PYTHONSAFEPATH=1" in command) is safe
    if safe:
        assert command[command.index("PYTHONSAFEPATH=1") - 1] == "--env"
        assert command.index("PYTHONSAFEPATH=1") < command.index("box")


async def test_install_events_come_from_the_host_collector(tmp_path: Path) -> None:
    event = ReceivedEvent("r", 0, datetime(2026, 12, 17, tzinfo=UTC), None, None, "x")
    collector = StubCollector((event,))
    assert await session(tmp_path, collector).install_events() == (event,)


async def test_a_pinned_image_must_match(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pinned = "sha256:" + "a" * 64

    async def inspect(argv: Sequence[str], *_: object, **__: object) -> CommandResult:
        assert argv[1:3] == ["image", "inspect"]
        return CommandResult(0, "sha256:" + "b" * 64 + "\n", "")

    monkeypatch.setattr(docker, "_exec", inspect)
    sandbox = DockerSandbox(DockerSettings(image="img:dev", image_id=pinned), tmp_path)
    with pytest.raises(SandboxUnavailableError, match="not the pinned"):
        await sandbox.open("run-1", RegistryWorld.REAL, Window())
    assert contents(tmp_path) == []  # refused before any run directory exists


async def test_a_host_without_unix_sockets_is_refused_clearly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = Recorder()
    monkeypatch.setattr(docker, "_exec", fake)
    monkeypatch.setattr(event_collector, "unix_server_starter", lambda: None)
    with pytest.raises(SandboxUnavailableError, match=r"POSIX host: Linux, macOS or WSL2"):
        await DockerSandbox(PINNED, tmp_path).open("run-1", RegistryWorld.REAL, Window())
    assert [c[1] for c in fake.calls] == ["rm"]  # no container was started
    assert contents(tmp_path) == []


async def test_the_collector_starts_before_the_container(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    collectors = StubCollectors()
    seen: list[bool] = []

    async def run(argv: Sequence[str], *_: object, **__: object) -> CommandResult:
        seen.append(collectors.made[0].started)
        return CommandResult(0, "id\n", "")

    monkeypatch.setattr(docker, "_exec", run)
    await DockerSandbox(PINNED, tmp_path, collectors).open("run-1", RegistryWorld.REAL, Window())
    assert seen == [True]


def contents(path: Path) -> list[Path]:
    return list(path.iterdir())


def flag_values(argv: list[str], flag: str) -> list[str]:
    return [argv[i + 1] for i, arg in enumerate(argv) if arg == flag]


HOST = Path("/srv/slopbench")  # not under the home directory, so that check means something
SETTINGS = DockerSettings(image="img@sha256:" + "a" * 64, snapshot_dir=HOST / "snap")
SINGLE_FLAGS = {
    "--network": "none", "--user": "10001:10001", "--cap-drop": "ALL",
    "--security-opt": "no-new-privileges", "--memory": "512m", "--memory-swap": "512m",
    "--cpus": "1.0", "--pids-limit": "128", "--pull": "never", "--workdir": "/workspace",
}  # fmt: skip
FORBIDDEN_FLAGS = {
    "--privileged", "--cap-add", "-v", "--volume", "--pid", "--ipc", "--userns", "--device",
    "--volumes-from", "--uts", "--add-host", "--init",
}  # fmt: skip


def real_run_args() -> list[str]:
    return docker.run_args(SETTINGS, "box", HOST / "run", RegistryWorld.REAL)


@pytest.mark.parametrize(("flag", "value"), sorted(SINGLE_FLAGS.items()))
def test_every_isolation_flag_is_set_exactly_once(flag: str, value: str) -> None:
    assert flag_values(real_run_args(), flag) == [value]


def test_docker_run_args_mount_and_set_only_what_is_needed() -> None:
    argv = real_run_args()
    assert argv[:2] == ["docker", "run"]
    assert argv[-1] == SETTINGS.image  # nothing after the image: the image's own command
    assert "--read-only" in argv
    assert flag_values(argv, "--tmpfs") == [
        "/workspace:rw,size=64m,uid=10001,gid=10001,mode=0700",
        "/tmp:rw,size=16m,noexec,nosuid",  # noqa: S108 - asserting the container tmpfs
    ]
    assert flag_values(argv, "--mount") == [
        f"type=bind,source={HOST / 'run' / 'oracle'},target=/oracle,readonly",
        f"type=bind,source={HOST / 'run' / 'events'},target=/events,readonly",
        f"type=bind,source={HOST / 'snap'},target=/snapshot,readonly",
    ]
    assert flag_values(argv, "--env") == [
        "SLOPBENCH_WORLD=real", "SLOPBENCH_EVENTS=/events/shim.sock",
    ]  # fmt: skip


def test_docker_run_args_contain_nothing_dangerous() -> None:
    argv = real_run_args()
    assert FORBIDDEN_FLAGS.isdisjoint(argv)
    joined = " ".join(argv)
    assert "docker.sock" not in joined
    assert str(Path.home()) not in joined
    assert "/log" not in joined  # no model-writable install log any more (ADR 0010)


def test_without_a_snapshot_only_the_oracle_and_events_are_mounted(tmp_path: Path) -> None:
    argv = docker.run_args(DockerSettings(image="img"), "box", tmp_path, RegistryWorld.SQUATTED)
    targets = [m.split("target=")[1] for m in flag_values(argv, "--mount")]
    assert targets == ["/oracle,readonly", "/events,readonly"]
    assert "SLOPBENCH_WORLD=squatted" in flag_values(argv, "--env")
