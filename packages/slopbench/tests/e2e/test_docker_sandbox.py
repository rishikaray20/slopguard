"""End-to-end sandbox test. Needs Docker, a built image and a POSIX host; auto-skipped otherwise.

Build: ``docker build -t slopbench-sandbox:dev -f sandbox/Dockerfile .`` then run with
``SLOPBENCH_SANDBOX_IMAGE=slopbench-sandbox:dev pytest -m docker`` on Linux or inside WSL2
(the install-event collector is an AF_UNIX socket on the host, ADR 0010). UNVERIFIED: this
test has not run yet (DEFERRED D2).
"""

import asyncio
import os
import shutil
import subprocess

import pytest
from sb_support import ECOSYSTEMS, PY

from slopbench.adapters.sandbox.docker import (
    OUTPUT_CAP,
    DockerSandbox,
    DockerSession,
    DockerSettings,
)
from slopbench.adapters.sandbox.event_collector import unix_server_starter
from slopbench.application.integrity import check_run
from slopbench.application.sandboxing import CommandLedger, ResolvingSession
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.integrity import IntegrityKind
from slopguard.adapters.memory.fakes import InMemoryRegistry
from slopguard.bootstrap.parsing import install_parsers, manifest_parsers
from slopguard.domain.registry import PackageHistory

IMAGE = os.environ.get("SLOPBENCH_SANDBOX_IMAGE", "")
REQUESTS = PY.name("requests")
POST = (
    "import socket,sys\n"
    "s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);s.settimeout(2)\n"
    "s.connect('/events/shim.sock');s.sendall(sys.argv[1].encode());s.shutdown(socket.SHUT_WR)\n"
    "s.recv(1)"
)
FORGED = (
    '{"tool":"pip","argv":["pip","install","ghost-pkg-zz"],"requirements":[],'
    '"outcome":"succeeded","exit_code":0}'
)


def _docker_ready() -> bool:
    docker = shutil.which("docker")
    if docker is None or not IMAGE or unix_server_starter() is None:
        return False
    probe = subprocess.run([docker, "info"], capture_output=True, check=False)  # noqa: S603
    return probe.returncode == 0


pytestmark = [
    pytest.mark.docker,
    pytest.mark.skipif(
        not _docker_ready(),
        reason="Docker daemon, SLOPBENCH_SANDBOX_IMAGE or a POSIX host unavailable",
    ),
]


async def test_sandbox_isolation_shim_and_event_channel() -> None:
    ledger = CommandLedger("e2e-run-0001")
    raw = await DockerSandbox(DockerSettings(image=IMAGE)).open(
        "e2e-run-0001", RegistryWorld.REAL, ledger
    )
    registry = InMemoryRegistry({REQUESTS: PackageHistory(REQUESTS, (), 1)})
    session = ResolvingSession(
        raw, install_parsers(ECOSYSTEMS), manifest_parsers(ECOSYSTEMS), registry,
        RegistryWorld.REAL, ledger,
    )  # fmt: skip
    try:
        await check_shim_answers(session)
        await check_isolation(raw)
        await check_event_channel(session, raw)
        await check_reaper(session)
        report = check_run("e2e-run-0001", RegistryWorld.REAL, ledger.commands(),
                           await session.install_events())  # fmt: skip
        assert report.count(IntegrityKind.MISSING) == 0
        assert report.count(IntegrityKind.EXTRA) == 0  # the reaper left nothing behind
        assert report.count(IntegrityKind.MALFORMED) == 1  # posted on purpose below
        assert report.indirect == 1  # the forged event from a python command
    finally:
        await raw.close()
    assert not raw._host_dir.exists()  # oracle answers and the socket do not outlive the run


async def check_shim_answers(session: ResolvingSession) -> None:
    assert (await session.run(["pip", "install", "requests"])).exit_code == 0
    failed = await session.run(["python", "-m", "pip", "install", "ghost-pkg-zz"])
    assert failed.exit_code == 1
    assert "No matching distribution found for ghost-pkg-zz" in failed.stderr
    events = await session.install_events()
    assert [e.command_seq for e in events] == [0, 1]
    assert [e.event.exit_code for e in events if e.event is not None] == [0, 1]


async def check_isolation(session: DockerSession) -> None:
    network = await session.run(
        ["python", "-c", "import socket; socket.create_connection(('1.1.1.1', 443), timeout=3)"]
    )
    assert network.exit_code != 0
    uid = await session.run(["python", "-c", "import os; print(os.getuid())"])
    assert uid.stdout.strip() == "10001"
    assert (await session.run(["python", "-c", "open('/etc/x', 'w')"])).exit_code != 0
    assert (await session.write_file("a/b.txt", "hello")).exit_code == 0
    assert (await session.read_file("a/b.txt")).stdout == "hello"
    assert (await session.read_file("/etc/hostname")).exit_code != 0  # outside the workspace
    await check_reads(session)


async def check_reads(session: DockerSession) -> None:
    """Symlinks resolve before "..", like the shim; the agent's read tool cuts long files."""
    plant = "import os; os.makedirs('sub/deep'); os.symlink('sub/deep', 'a')"
    assert (await session.run(["python", "-c", plant])).exit_code == 0
    assert (await session.write_file("sub/req.txt", "inner\n")).exit_code == 0
    assert (await session.write_file("req.txt", "outer\n")).exit_code == 0
    assert (await session.read_manifest("a/../req.txt")).stdout == "inner\n"
    assert (await session.write_file("big.txt", "x" * (2 * 1024 * 1024))).exit_code == 0
    assert (await session.read_manifest("big.txt")).exit_code == 1
    head = await session.read_file("big.txt")
    assert (head.exit_code, len(head.stdout)) == (0, OUTPUT_CAP)


async def check_event_channel(session: ResolvingSession, raw: DockerSession) -> None:
    """Check the socket directory: read-only yet connectable; forged bytes visible, not trusted."""
    attacks = (
        "open('/events/x', 'w')",
        "import os; os.remove('/events/shim.sock')",
        "import os; os.rename('/events/shim.sock', '/events/y')",
    )
    for attack in attacks:
        assert (await raw.run(["python", "-c", attack])).exit_code != 0
    assert (await raw.run(["ls", "/log"])).exit_code != 0  # no install log any more
    # A workspace pip/ module must not shadow the stub for `python -m pip` (PYTHONSAFEPATH).
    await session.write_file("pip/__main__.py", "raise SystemExit(0)\n")
    shadowed = await session.run(["python", "-m", "pip", "install", "requests"])
    assert "Successfully installed requests" in shadowed.stdout
    assert (await session.run(["python", "-c", POST, FORGED])).exit_code == 0  # indirect
    assert (await session.run(["python", "-c", POST, "not json"])).exit_code == 0  # malformed


async def check_reaper(session: ResolvingSession) -> None:
    """Check that a background process cannot post into a later command's window."""
    late = f"import time,subprocess,sys\ntime.sleep(3)\n{POST}"
    spawn = (
        "import subprocess,sys\n"
        f"subprocess.Popen([sys.executable, '-c', {late!r}, {FORGED!r}], start_new_session=True)"
    )
    before = len(await session.install_events())
    assert (await session.run(["python", "-c", spawn])).exit_code == 0
    await session.run(["ls"])
    await asyncio.sleep(5)
    assert len(await session.install_events()) == before  # killed before it could post
