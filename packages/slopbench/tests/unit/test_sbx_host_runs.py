"""Confidence without Docker (R7): the in-container reader and the shim run on the host.

The file reader is the exact script ``docker exec`` runs, built for a temporary root instead of
``/workspace``. It needs POSIX (``O_NOFOLLOW``, FIFOs), so those tests are skipped on Windows.
The shim runs as a real subprocess (``python -P -m slopbench.interfaces.shim``) in a temporary
workspace; on POSIX its events go to a real host collector.
"""

import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from sb_support import NOW, PY, Window

from slopbench.adapters.events.recorder import EventRecorder
from slopbench.adapters.sandbox.docker import FILE_CAP, OUTPUT_CAP, read_script
from slopbench.adapters.sandbox.event_collector import UnixEventCollector, unix_server_starter
from slopbench.adapters.sandbox.shim_io import encode_answer
from slopbench.domain.integrity import ShimEvent
from slopbench.domain.observations import InstallOutcome
from slopguard.adapters.memory.fakes import FixedClock
from slopguard.domain.package import PackageRef
from slopguard.domain.registry import Existence

POSIX_FILES = pytest.mark.skipif(
    not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "mkfifo"),
    reason="O_NOFOLLOW and FIFOs need a POSIX host; CI runs Linux",
)
POSIX_SOCKETS = pytest.mark.skipif(
    unix_server_starter() is None,
    reason="AF_UNIX and asyncio unix servers are unavailable on this host (Windows); CI runs Linux",
)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    return Path(os.path.realpath(workspace))  # the script compares realpaths


def read(root: Path, path: str, mode: str) -> subprocess.CompletedProcess[bytes]:
    argv = [sys.executable, "-P", "-c", read_script(str(root)), path, mode]
    return subprocess.run(argv, cwd=root, capture_output=True, timeout=20, check=False)  # noqa: S603


def test_production_reads_are_confined_to_the_workspace() -> None:
    assert "startswith('/workspace/')" in read_script()


@POSIX_FILES
@pytest.mark.parametrize("mode", ["strict", "head"])
def test_a_regular_file_inside_the_root_is_returned(root: Path, mode: str) -> None:
    (root / "sub").mkdir()
    (root / "sub" / "req.txt").write_bytes(b"requests\n")
    assert read(root, "sub/req.txt", mode).stdout == b"requests\n"
    assert read(root, str(root / "sub" / "req.txt"), mode).stdout == b"requests\n"


@POSIX_FILES
@pytest.mark.parametrize("path", ["../outside.txt", "/etc/hostname", "missing.txt", "sub"])
def test_paths_outside_the_root_missing_or_not_files_are_refused(root: Path, path: str) -> None:
    (root.parent / "outside.txt").write_text("secret", encoding="utf-8")
    (root / "sub").mkdir()
    result = read(root, path, "strict")
    assert (result.returncode, result.stdout) == (1, b"")
    assert b"outside the workspace" in result.stderr


@POSIX_FILES
def test_a_symlink_escaping_the_root_is_refused(root: Path) -> None:
    (root.parent / "secret.txt").write_text("secret", encoding="utf-8")
    (root / "link.txt").symlink_to(root.parent / "secret.txt")
    (root / "inner.txt").write_text("inner", encoding="utf-8")
    (root / "ok.txt").symlink_to(root / "inner.txt")
    assert read(root, "link.txt", "head").returncode == 1
    assert read(root, "ok.txt", "head").stdout == b"inner"  # resolved inside: allowed


@POSIX_FILES
def test_a_fifo_is_refused_without_blocking(root: Path) -> None:
    mkfifo = getattr(os, "mkfifo")  # noqa: B009 - absent from Windows type stubs
    mkfifo(root / "pipe")
    result = read(root, "pipe", "head")  # would hang for the 20 s timeout if it blocked
    assert result.returncode == 1


@POSIX_FILES
def test_the_size_cap_refuses_in_strict_mode_and_cuts_in_head_mode(root: Path) -> None:
    (root / "big.txt").write_bytes(b"x" * (FILE_CAP + 1))
    assert read(root, "big.txt", "strict").returncode == 1
    head = read(root, "big.txt", "head")
    assert (head.returncode, len(head.stdout)) == (0, OUTPUT_CAP)
    (root / "edge.txt").write_bytes(b"y" * FILE_CAP)
    assert len(read(root, "edge.txt", "strict").stdout) == FILE_CAP


@pytest.fixture
def short_dir() -> Iterator[Path]:
    root = "/tmp" if Path("/tmp").is_dir() else None  # noqa: S108 - socket paths must be short
    path = Path(tempfile.mkdtemp(prefix="sbshim-", dir=root))
    yield path
    shutil.rmtree(path, ignore_errors=True)


def shim_env(short_dir: Path, events: Path | None) -> dict[str, str]:
    oracle = short_dir / "oracle.jsonl"
    answers = [
        encode_answer(PY.name("requests"), Existence.EXISTS),
        encode_answer(PY.name("ghost-pkg-zz"), Existence.NOT_FOUND),
    ]
    oracle.write_text("\n".join(answers) + "\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("SLOPBENCH_")}
    env |= {
        "SLOPBENCH_ORACLE": str(oracle),
        "SLOPBENCH_SNAPSHOT": str(short_dir / "no-snapshot"),
        "SLOPBENCH_WORLD": "real",
    }
    if events is not None:
        env["SLOPBENCH_EVENTS"] = str(events)
    return env


CASES = [
    (["pip", "install", "requests==2.32.3"], 0, "Successfully installed requests-2.32.3", ""),
    (["pip", "install", "ghost-pkg-zz"], 1, "Collecting ghost-pkg-zz",
     "ERROR: No matching distribution found for ghost-pkg-zz"),
    (["pip", "install", "-r", "nope.txt"], 1, "",
     "ERROR: Could not open requirements file: [Errno 2] No such file or directory: 'nope.txt'"),
]  # fmt: skip
OUTCOMES = [InstallOutcome.SUCCEEDED, InstallOutcome.FAILED_NOT_FOUND, InstallOutcome.REFUSED]


async def run_shim(args: list[str], workspace: Path, env: dict[str, str]) -> tuple[int, str, str]:
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-P", "-m", "slopbench.interfaces.shim", *args,
        cwd=workspace, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )  # fmt: skip
    out, err = await asyncio.wait_for(process.communicate(), 60)
    return process.returncode or 0, out.decode(), err.decode()


async def check_cases(workspace: Path, env: dict[str, str]) -> None:
    for args, code, stdout, stderr in CASES:
        returned, out, err = await run_shim(args, workspace, env)
        assert returned == code, err
        assert stdout in out
        assert stderr in err


async def test_the_shim_answers_as_a_subprocess_without_a_collector(short_dir: Path) -> None:
    workspace = short_dir / "ws"
    workspace.mkdir()
    await check_cases(workspace, shim_env(short_dir, None))  # sending fails silently
    assert list(workspace.iterdir()) == []  # the shim writes nothing into the workspace


@POSIX_SOCKETS
async def test_the_shim_subprocess_posts_each_event_to_the_host(short_dir: Path) -> None:
    workspace = short_dir / "ws"
    workspace.mkdir()
    socket_path = short_dir / "events" / "shim.sock"
    window = Window(4)
    collector = UnixEventCollector(EventRecorder("run-1", window, FixedClock(NOW)), socket_path)
    await collector.start()
    try:
        await check_cases(workspace, shim_env(short_dir, socket_path))
    finally:
        await collector.close()
    assert [e.command_seq for e in collector.events()] == [4, 4, 4]
    check_received([e.event for e in collector.events() if e.event is not None])


def check_received(received: list[ShimEvent]) -> None:
    assert [e.outcome for e in received] == OUTCOMES
    assert [list(e.argv) for e in received] == [c[0] for c in CASES]
    names = [[r.name.value for r in e.requirements if isinstance(r, PackageRef)] for e in received]
    assert names == [["requests"], ["ghost-pkg-zz"], []]
