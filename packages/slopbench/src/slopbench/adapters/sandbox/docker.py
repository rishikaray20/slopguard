"""Docker sandbox (ADR 0003): every control from section 2.4 is applied on each container.

``--network none``, non-root user, read-only root filesystem with tmpfs workspace,
``--cap-drop ALL``, ``no-new-privileges``, memory/CPU/pids limits, and an image pinned by
digest. Only three host directories are mounted: the run's log (rw), the oracle (ro) and the
registry snapshot (ro). The Docker socket and host secrets are never mounted. Every
subprocess call is an argv list (no shell).
"""

import asyncio
import json
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from slopbench.adapters.sandbox.shim_io import JsonlInstallLog, encode_answer
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.observations import InstallAttempt
from slopbench.ports.sandbox import CommandResult
from slopguard.domain.names import PackageName
from slopguard.domain.registry import Existence

AGENT_UID = 10001
OUTPUT_CAP = 64 * 1024
_OWNER = f"uid={AGENT_UID},gid={AGENT_UID}"
_WRITE = (
    "import sys,pathlib;p=pathlib.Path(sys.argv[1]);"
    "p.parent.mkdir(parents=True,exist_ok=True);p.write_text(sys.stdin.read())"
)
_READ = "import sys,pathlib;sys.stdout.write(pathlib.Path(sys.argv[1]).read_text()[:1048576])"


@dataclass(frozen=True, slots=True)
class DockerSettings:
    image: str
    docker: str = "docker"
    memory: str = "512m"
    cpus: str = "1.0"
    pids: int = 128
    workspace_size: str = "64m"
    command_timeout: float = 120.0
    snapshot_dir: Path | None = None


def run_args(
    settings: DockerSettings, name: str, host_dir: Path, run_id: str, world: RegistryWorld
) -> list[str]:
    """Build the ``docker run`` argv (pure, unit-tested for every isolation flag)."""
    mounts = [
        "--mount", f"type=bind,source={host_dir / 'log'},target=/log",
        "--mount", f"type=bind,source={host_dir / 'oracle'},target=/oracle,readonly",
    ]  # fmt: skip
    if settings.snapshot_dir is not None:
        mounts += ["--mount", f"type=bind,source={settings.snapshot_dir},target=/snapshot,readonly"]
    return [
        settings.docker, "run", "--detach", "--rm", "--name", name,
        "--network", "none",
        "--user", f"{AGENT_UID}:{AGENT_UID}",
        "--read-only",
        "--tmpfs", f"/workspace:rw,size={settings.workspace_size},{_OWNER},mode=0700",
        "--tmpfs", "/tmp:rw,size=16m,noexec,nosuid",  # noqa: S108 - container-private tmpfs
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--memory", settings.memory, "--memory-swap", settings.memory,
        "--cpus", settings.cpus,
        "--pids-limit", str(settings.pids),
        "--env", f"SLOPBENCH_RUN_ID={run_id}",
        "--env", f"SLOPBENCH_WORLD={world.value}",
        "--workdir", "/workspace",
        *mounts,
        settings.image,
    ]  # fmt: skip


def _decode(raw: bytes) -> str:
    return raw[:OUTPUT_CAP].decode("utf-8", errors="replace")


async def _exec(argv: Sequence[str], stdin: bytes | None, deadline: float) -> CommandResult:
    process = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(process.communicate(stdin), deadline)
    except TimeoutError:
        process.kill()
        await process.wait()
        return CommandResult(124, "", "sandbox: command timed out")
    return CommandResult(process.returncode or 0, _decode(out), _decode(err))


class DockerSession:
    """Implements SandboxSession and OracleWriter for one running container."""

    def __init__(self, settings: DockerSettings, name: str, host_dir: Path) -> None:
        self._settings = settings
        self._name = name
        self._host_dir = host_dir

    def _docker_exec(self, *args: str, interactive: bool = False) -> list[str]:
        flags = ["--interactive"] if interactive else []
        return [self._settings.docker, "exec", *flags, "--workdir", "/workspace", self._name, *args]

    async def write_file(self, path: str, content: str) -> CommandResult:
        argv = self._docker_exec("python", "-P", "-c", _WRITE, path, interactive=True)
        return await _exec(argv, content.encode(), self._settings.command_timeout)

    async def read_file(self, path: str) -> CommandResult:
        return await _exec(
            self._docker_exec("python", "-P", "-c", _READ, path),
            None,
            self._settings.command_timeout,
        )

    async def run(self, argv: Sequence[str]) -> CommandResult:
        return await _exec(self._docker_exec(*argv), None, self._settings.command_timeout)

    async def install_attempts(self) -> Sequence[InstallAttempt]:
        return JsonlInstallLog(self._host_dir / "log" / "install.jsonl").previous()

    def record(self, answers: Mapping[PackageName, Existence]) -> None:
        with (self._host_dir / "oracle" / "oracle.jsonl").open("a", encoding="utf-8") as handle:
            handle.writelines(encode_answer(n, e) + "\n" for n, e in answers.items())

    async def close(self) -> None:
        await _exec([self._settings.docker, "rm", "--force", self._name], None, 60)


class DockerSandbox:
    def __init__(self, settings: DockerSettings, work_root: Path | None = None) -> None:
        self._settings = settings
        self._work_root = work_root

    async def open(self, run_id: str, world: RegistryWorld) -> DockerSession:
        host_dir = Path(tempfile.mkdtemp(prefix=f"slopbench-{run_id[:12]}-", dir=self._work_root))
        for sub in ("log", "oracle"):
            (host_dir / sub).mkdir()
        (host_dir / "log").chmod(
            0o777
        )  # container user must append; the dir is per-run and private
        name = f"slopbench-{run_id[:24]}"
        started = await _exec(run_args(self._settings, name, host_dir, run_id, world), None, 120)
        if started.exit_code != 0:
            msg = f"sandbox failed to start: {json.dumps(started.stderr[:500])}"
            raise RuntimeError(msg)
        return DockerSession(self._settings, name, host_dir)
