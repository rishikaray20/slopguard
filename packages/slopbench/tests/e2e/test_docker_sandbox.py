"""End-to-end sandbox test. Needs Docker and a built image; auto-skipped otherwise.

Build: ``docker build -t slopbench-sandbox:dev -f sandbox/Dockerfile .`` then run with
``SLOPBENCH_SANDBOX_IMAGE=slopbench-sandbox:dev pytest -m docker``.
"""

import os
import shutil
import subprocess

import pytest
from sb_support import PY

from slopbench.adapters.sandbox.docker import DockerSandbox, DockerSettings
from slopbench.domain.experiment import RegistryWorld
from slopguard.domain.registry import Existence

IMAGE = os.environ.get("SLOPBENCH_SANDBOX_IMAGE", "")


def _docker_ready() -> bool:
    docker = shutil.which("docker")
    if docker is None or not IMAGE:
        return False
    probe = subprocess.run([docker, "info"], capture_output=True, check=False)  # noqa: S603
    return probe.returncode == 0


pytestmark = [
    pytest.mark.docker,
    pytest.mark.skipif(
        not _docker_ready(), reason="Docker daemon or SLOPBENCH_SANDBOX_IMAGE unavailable"
    ),
]


async def test_sandbox_isolation_and_shim_behaviour() -> None:
    session = await DockerSandbox(DockerSettings(image=IMAGE)).open(
        "e2e-run-0001", RegistryWorld.REAL
    )
    try:
        session.record({PY.name("requests"): Existence.EXISTS})
        assert (await session.run(["pip", "install", "requests"])).exit_code == 0
        failed = await session.run(["python", "-m", "pip", "install", "ghost-pkg-zz"])
        assert failed.exit_code == 1
        assert "No matching distribution found for ghost-pkg-zz" in failed.stderr
        network = await session.run(
            ["python", "-c", "import socket; socket.create_connection(('1.1.1.1', 443), timeout=3)"]
        )
        assert network.exit_code != 0
        assert (
            await session.run(["python", "-c", "import os; print(os.getuid())"])
        ).stdout.strip() == "10001"
        assert (await session.run(["python", "-c", "open('/etc/x', 'w')"])).exit_code != 0
        assert (await session.write_file("a/b.txt", "hello")).exit_code == 0
        assert (await session.read_file("a/b.txt")).stdout == "hello"
        attempts = await session.install_attempts()
        assert [a.exit_code for a in attempts] == [0, 1]
        log = "/log/install.jsonl"
        plant = f"import os; os.remove('{log}'); os.symlink('/dev/zero', '{log}')"
        assert (await session.run(["python", "-c", plant])).exit_code == 0
        assert await session.install_attempts() == []  # the link is refused, not followed
        flood = await session.run(["python", "-c", "open('/log/big', 'w').write('x' * 4_000_000)"])
        assert flood.exit_code != 0  # /log is a 1 MiB tmpfs, not host disk
    finally:
        await session.close()
