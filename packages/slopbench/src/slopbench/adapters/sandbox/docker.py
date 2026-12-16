"""Docker sandbox (ADR 0003): every control from section 2.4 is applied on each container.

``--network none``, non-root user, read-only root filesystem with tmpfs workspace,
``--cap-drop ALL``, ``no-new-privileges``, memory/CPU/pids limits, and an image pinned by
digest. Only two host directories are mounted, both read-only: the oracle and the registry
snapshot. The install log lives on a size-capped tmpfs inside the container and is read back
through ``docker exec`` with a byte cap, no symlink following and a non-blocking open, so
model-controlled code cannot make the host follow a link, stall on a FIFO or fill its disk.
Images are never pulled (``--pull never``) and, when ``image_id`` is set, must match it.
Commands are killed inside the container on timeout (``timeout -s KILL``), and their output is
read with a streaming cap. The docker client is killed and reaped on every exit path,
cancellation included. A container that fails to start is removed by name, and the per-run
host directory (the oracle) is deleted when the session closes. The Docker socket and host
secrets are never mounted. Every subprocess call is an argv list (no shell).
"""

import asyncio
import contextlib
import json
import shutil
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from slopbench.adapters.sandbox.shim_io import MAX_WORKSPACE_FILE, decode_attempts, encode_answer
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.observations import InstallAttempt
from slopbench.ports.sandbox import CommandResult, SandboxUnavailableError
from slopguard.domain.names import PackageName
from slopguard.domain.registry import Existence

AGENT_UID = 10001
OUTPUT_CAP = 64 * 1024
LOG_CAP = 1024 * 1024
FILE_CAP = MAX_WORKSPACE_FILE  # the shim's LocalWorkspace reads at most this much
_CHUNK = 64 * 1024
_GRACE = 10.0  # host-side margin over the in-container timeout
_OWNER = f"uid={AGENT_UID},gid={AGENT_UID}"
_WRITE = (
    "import sys,pathlib;p=pathlib.Path(sys.argv[1]);"
    "p.parent.mkdir(parents=True,exist_ok=True);p.write_text(sys.stdin.read())"
)
# Reads a workspace file. The path is resolved like the shim's LocalWorkspace (realpath:
# symlinks before ".."), must stay inside /workspace and be a regular file (a FIFO cannot block
# the non-blocking open). argv[2] is the size limit: with "strict" (read_manifest) a file over
# FILE_CAP is refused, as the shim refuses it; otherwise (the agent's read tool) the first
# OUTPUT_CAP bytes are returned. Refusals exit with code 1.
_READ = (
    "import os,stat,sys\n"
    "def no():\n sys.stderr.write('read_file: missing, not a regular file or outside the "
    "workspace\\n');sys.exit(1)\n"
    "p=os.path.realpath(sys.argv[1])\n"
    "if not p.startswith('/workspace/'):\n no()\n"
    "try:\n fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)\n"
    "except OSError:\n no()\n"
    "s=os.fstat(fd)\n"
    "strict=sys.argv[2]=='strict'\n"
    f"if not stat.S_ISREG(s.st_mode) or (strict and s.st_size>{FILE_CAP}):\n no()\n"
    f"sys.stdout.buffer.write(os.fdopen(fd,'rb').read({FILE_CAP} if strict else {OUTPUT_CAP}))"
)
# Reads the install log without following a symlink the model may have planted, regular files
# only, at most LOG_CAP bytes. O_NONBLOCK makes a planted FIFO open at once (and be refused)
# instead of blocking; regular files ignore the flag. A missing log prints nothing.
_READ_LOG = (
    "import os,stat,sys\n"
    "try:\n fd=os.open('/log/install.jsonl',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)\n"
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
    """Write stdin; a child that exits without reading it is not an error (as communicate())."""
    if stdin is None or process.stdin is None:
        return
    with contextlib.suppress(BrokenPipeError, ConnectionResetError):
        process.stdin.write(stdin)
        await process.stdin.drain()
    process.stdin.close()


async def _reap(process: asyncio.subprocess.Process) -> None:
    """Kill the child if it is still running and wait for it, so nothing is left behind."""
    if process.returncode is None:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()


async def _collect(
    process: asyncio.subprocess.Process, stdin: bytes | None, deadline: float, cap: int
) -> CommandResult:
    out_task = asyncio.ensure_future(read_capped(process.stdout, cap))
    err_task = asyncio.ensure_future(read_capped(process.stderr, cap))
    feed_task = asyncio.ensure_future(_feed(process, stdin))
    try:
        await asyncio.wait_for(asyncio.gather(feed_task, out_task, err_task), deadline)
        await asyncio.wait_for(process.wait(), _GRACE)
    except TimeoutError:
        return CommandResult(124, "", "sandbox: command timed out")
    finally:
        for task in (feed_task, out_task, err_task):
            task.cancel()  # a no-op once finished; stops every part on any other exit
    out, err = out_task.result(), err_task.result()
    return CommandResult(process.returncode or 0, _decode(out, cap), _decode(err, cap))


async def _exec(
    argv: Sequence[str], stdin: bytes | None, deadline: float, cap: int = OUTPUT_CAP
) -> CommandResult:
    process = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        return await _collect(process, stdin, deadline, cap)
    finally:  # timeout, error or cancellation: the client never outlives the call
        await _reap(process)


def _remove_dir(path: Path) -> None:
    with contextlib.suppress(FileNotFoundError):
        shutil.rmtree(path)


async def _remove(settings: DockerSettings, name: str, host_dir: Path) -> None:
    """Remove the container by name and the per-run host directory (oracle answers)."""
    try:
        with contextlib.suppress(OSError):
            await _exec([settings.docker, "rm", "--force", name], None, 60)
    finally:
        _remove_dir(host_dir)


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
        """Serve the agent's read tool: confined like the shim, long files cut to OUTPUT_CAP."""
        argv = self._docker_exec("python", "-P", "-c", _READ, path, "head")
        return await _exec(argv, None, self._deadline())

    async def read_manifest(self, path: str) -> CommandResult:
        """Read like the shim does (same resolution, confinement and 1 MiB cap)."""
        argv = self._docker_exec("python", "-P", "-c", _READ, path, "strict")
        return await _exec(argv, None, self._deadline(), cap=FILE_CAP)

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
        await _remove(self._settings, self._name, self._host_dir)


class DockerSandbox:
    def __init__(self, settings: DockerSettings, work_root: Path | None = None) -> None:
        self._settings = settings
        self._work_root = work_root

    async def open(self, run_id: str, world: RegistryWorld) -> DockerSession:
        await self._check_image()
        host_dir = Path(tempfile.mkdtemp(prefix=f"slopbench-{run_id[:12]}-", dir=self._work_root))
        name = f"slopbench-{run_id[:24]}"
        try:
            await self._start(name, host_dir, run_id, world)
        except BaseException:  # failure, timeout or cancellation: leave nothing behind
            await _remove(self._settings, name, host_dir)
            raise
        return DockerSession(self._settings, name, host_dir)

    async def _start(self, name: str, host_dir: Path, run_id: str, world: RegistryWorld) -> None:
        (host_dir / "oracle").mkdir()
        started = await _exec(run_args(self._settings, name, host_dir, run_id, world), None, 120)
        if started.exit_code != 0:
            msg = f"sandbox failed to start: {json.dumps(started.stderr[:500])}"
            raise SandboxUnavailableError(msg)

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
