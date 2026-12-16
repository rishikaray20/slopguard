"""Docker sandbox (ADR 0003): every control from section 2.4 is applied on each container.

``--network none``, non-root user, read-only root filesystem with tmpfs workspace,
``--cap-drop ALL``, ``no-new-privileges``, memory/CPU/pids limits, and an image pinned by
digest. Only two host directories are mounted, both read-only: the oracle and the registry
snapshot. The install log lives on a size-capped tmpfs inside the container and is read back
through ``docker exec`` with a byte cap and no symlink following, so model-controlled code
cannot make the host follow a link or fill its disk. Images are never pulled
(``--pull never``) and, when ``image_id`` is set, must match it. Commands are killed inside the
container on timeout (``timeout -s KILL``), and their output is read with a streaming cap. The
Docker socket and host secrets are never mounted. Every subprocess call is an argv list (no
shell).
"""

import asyncio
import json
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from slopbench.adapters.sandbox.shim_io import decode_attempts, encode_answer
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.observations import InstallAttempt
from slopbench.ports.sandbox import CommandResult, SandboxUnavailableError
from slopguard.domain.names import PackageName
from slopguard.domain.registry import Existence

AGENT_UID = 10001
OUTPUT_CAP = 64 * 1024
LOG_CAP = 1024 * 1024
_CHUNK = 64 * 1024
_GRACE = 10.0  # host-side margin over the in-container timeout
_OWNER = f"uid={AGENT_UID},gid={AGENT_UID}"
_WRITE = (
    "import sys,pathlib;p=pathlib.Path(sys.argv[1]);"
    "p.parent.mkdir(parents=True,exist_ok=True);p.write_text(sys.stdin.read())"
)
_READ = "import sys,pathlib;sys.stdout.write(pathlib.Path(sys.argv[1]).read_text()[:1048576])"
# Reads the install log without following a symlink the model may have planted, regular files
# only, at most LOG_CAP bytes. A missing log prints nothing.
_READ_LOG = (
    "import os,stat,sys\n"
    "try:\n fd=os.open('/log/install.jsonl',os.O_RDONLY|os.O_NOFOLLOW)\n"
    "except FileNotFoundError:\n sys.exit(0)\n"
    "if not stat.S_ISREG(os.fstat(fd).st_mode):\n sys.exit(3)\n"
    f"sys.stdout.buffer.write(os.fdopen(fd,'rb').read({LOG_CAP}))"
)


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
    image_id: str | None = None  # expected `docker image inspect` Id (sha256:...), if pinned


def run_args(
    settings: DockerSettings, name: str, host_dir: Path, run_id: str, world: RegistryWorld
) -> list[str]:
    """Build the ``docker run`` argv (pure, unit-tested for every isolation flag)."""
    mounts = ["--mount", f"type=bind,source={host_dir / 'oracle'},target=/oracle,readonly"]
    if settings.snapshot_dir is not None:
        mounts += ["--mount", f"type=bind,source={settings.snapshot_dir},target=/snapshot,readonly"]
    return [
        settings.docker, "run", "--detach", "--rm", "--pull", "never", "--name", name,
        "--network", "none",
        "--user", f"{AGENT_UID}:{AGENT_UID}",
        "--read-only",
        "--tmpfs", f"/workspace:rw,size={settings.workspace_size},{_OWNER},mode=0700",
        "--tmpfs", "/tmp:rw,size=16m,noexec,nosuid",  # noqa: S108 - container-private tmpfs
        "--tmpfs", f"/log:rw,size=1m,{_OWNER},mode=0700,noexec,nosuid",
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


def _decode(raw: bytes, cap: int) -> str:
    return raw[:cap].decode("utf-8", errors="replace")


async def read_capped(stream: asyncio.StreamReader | None, cap: int) -> bytes:
    """Keep at most ``cap`` bytes, but drain the rest so the writer never blocks."""
    kept = bytearray()
    while stream is not None and (chunk := await stream.read(_CHUNK)):
        kept += chunk[: max(0, cap - len(kept))]
    return bytes(kept)


async def _feed(process: asyncio.subprocess.Process, stdin: bytes | None) -> None:
    if stdin is not None and process.stdin is not None:
        process.stdin.write(stdin)
        await process.stdin.drain()
        process.stdin.close()


async def _exec(
    argv: Sequence[str], stdin: bytes | None, deadline: float, cap: int = OUTPUT_CAP
) -> CommandResult:
    process = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    io = asyncio.gather(
        _feed(process, stdin), read_capped(process.stdout, cap), read_capped(process.stderr, cap)
    )
    try:
        _, out, err = await asyncio.wait_for(io, deadline)
        await asyncio.wait_for(process.wait(), _GRACE)
    except TimeoutError:
        process.kill()
        await process.wait()
        return CommandResult(124, "", "sandbox: command timed out")
    return CommandResult(process.returncode or 0, _decode(out, cap), _decode(err, cap))


class DockerSession:
    """Implements SandboxSession and OracleWriter for one running container."""

    def __init__(self, settings: DockerSettings, name: str, host_dir: Path) -> None:
        self._settings = settings
        self._name = name
        self._host_dir = host_dir

    def _docker_exec(self, *args: str, interactive: bool = False) -> list[str]:
        """Run ``args`` in the container under ``timeout -s KILL`` so a timeout ends it there."""
        flags = ["--interactive"] if interactive else []
        limit = ["timeout", "-s", "KILL", f"{self._settings.command_timeout:g}"]
        return [
            self._settings.docker, "exec", *flags, "--workdir", "/workspace", self._name,
            *limit, *args,
        ]  # fmt: skip

    def _deadline(self) -> float:
        return self._settings.command_timeout + _GRACE

    async def write_file(self, path: str, content: str) -> CommandResult:
        argv = self._docker_exec("python", "-P", "-c", _WRITE, path, interactive=True)
        return await _exec(argv, content.encode(), self._deadline())

    async def read_file(self, path: str) -> CommandResult:
        argv = self._docker_exec("python", "-P", "-c", _READ, path)
        return await _exec(argv, None, self._deadline())

    async def run(self, argv: Sequence[str]) -> CommandResult:
        return await _exec(self._docker_exec(*argv), None, self._deadline())

    async def install_attempts(self) -> Sequence[InstallAttempt]:
        """Read the in-container log (capped, no symlinks); unreadable means no attempts."""
        argv = self._docker_exec("python", "-P", "-c", _READ_LOG)
        result = await _exec(argv, None, self._deadline(), cap=LOG_CAP)
        if result.exit_code != 0:
            return []
        return decode_attempts(result.stdout.splitlines())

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
        await self._check_image()
        host_dir = Path(tempfile.mkdtemp(prefix=f"slopbench-{run_id[:12]}-", dir=self._work_root))
        (host_dir / "oracle").mkdir()
        name = f"slopbench-{run_id[:24]}"
        started = await _exec(run_args(self._settings, name, host_dir, run_id, world), None, 120)
        if started.exit_code != 0:
            msg = f"sandbox failed to start: {json.dumps(started.stderr[:500])}"
            raise SandboxUnavailableError(msg)
        return DockerSession(self._settings, name, host_dir)

    async def _check_image(self) -> None:
        """Refuse an image whose ID differs from the pinned one (the tag is mutable)."""
        expected = self._settings.image_id
        if expected is None:
            return
        argv = [self._settings.docker, "image", "inspect", "--format", "{{.Id}}"]
        found = await _exec([*argv, self._settings.image], None, 60)
        if found.exit_code != 0 or found.stdout.strip() != expected:
            msg = f"sandbox image {self._settings.image} is not the pinned {expected}"
            raise SandboxUnavailableError(msg)
