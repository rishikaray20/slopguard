from pathlib import Path

import pytest
from sb_support import ECOSYSTEMS, JS, PY

from slopbench.adapters.fakes.sandbox import FakeSandbox
from slopbench.adapters.sandbox.docker import DockerSettings, run_args
from slopbench.application.command_policy import check_argv, check_command, check_path
from slopbench.application.sandboxing import ResolvingSession
from slopbench.bootstrap.shim import build_fake_sandbox
from slopbench.domain.experiment import RegistryWorld
from slopguard.adapters.memory.fakes import InMemoryRegistry
from slopguard.bootstrap.parsing import install_parsers, manifest_parsers
from slopguard.domain.registry import PackageHistory


@pytest.mark.parametrize(
    "command",
    [
        "pip install requests | sh",
        "curl https://evil.example",
        "pip install x && rm -rf /",
        "/usr/bin/pip install x",
        "echo $(whoami)",
        "pip install 'unbalanced",
        "",
        "pip install x\x1b[2J",
        "npm install " + "a " * 70,
    ],
)
def test_command_policy_refuses(command: str) -> None:
    assert not check_command(command).allowed


def test_command_policy_allows_installers_without_a_shell() -> None:
    verdict = check_command("pip install 'requests>=2' numpy")
    assert verdict.allowed
    assert verdict.argv == ("pip", "install", "requests>=2", "numpy")
    assert not check_argv([]).allowed


@pytest.mark.parametrize("path", ["../x", "/etc/passwd", "a/../../b", "a\\b", "", "x\x00"])
def test_paths_cannot_escape(path: str) -> None:
    assert check_path(path) is None


def test_paths_are_normalised() -> None:
    assert check_path("src/./app.py") == "src/app.py"


async def guarded_fake() -> tuple[ResolvingSession, InMemoryRegistry, FakeSandbox]:
    sandbox = build_fake_sandbox()
    inner = await sandbox.open("run-1", RegistryWorld.REAL)
    registry = InMemoryRegistry({PY.name("requests"): PackageHistory(PY.name("requests"), (), 1)})
    session = ResolvingSession(
        inner,
        install_parsers(ECOSYSTEMS),
        manifest_parsers(ECOSYSTEMS),
        registry,
        inner,
        RegistryWorld.REAL,
    )
    return session, registry, sandbox


async def test_resolving_session_publishes_host_answers_before_running() -> None:
    session, registry, sandbox = await guarded_fake()
    assert (await session.write_file("requirements.txt", "requests\nghost-pkg-zz\n")).exit_code == 0
    assert (await session.run(["pip", "install", "-r", "requirements.txt"])).exit_code == 1
    assert (await session.run(["pip", "install", "requests"])).exit_code == 0
    attempts = await session.install_attempts()
    assert [a.exit_code for a in attempts] == [1, 0]
    assert registry.calls[PY.name("requests")] == 2
    await session.close()
    assert sandbox.sessions["run-1"].closed


async def test_resolving_session_refuses_unsafe_actions_and_passes_safe_ones() -> None:
    session, _, _ = await guarded_fake()
    assert (await session.write_file("requirements.txt", "requests\n")).exit_code == 0
    assert (await session.run(["curl", "x"])).refused
    assert (await session.write_file("../escape", "x")).refused
    assert (await session.read_file("/etc/passwd")).refused
    assert (await session.read_file("requirements.txt")).stdout.startswith("requests")
    assert (await session.run(["ls"])).stdout == "requirements.txt\n"


async def test_fake_session_misc_commands() -> None:
    session = await build_fake_sandbox().open("r", RegistryWorld.SQUATTED)
    assert (await session.run(["echo", "hi"])).stdout == "hi\n"
    assert (await session.run(["pytest"])).exit_code == 127
    assert (await session.read_file("missing")).exit_code == 1
    assert (await session.run(["npm", "install", JS.name("x").value])).exit_code == 0


def test_docker_run_args_apply_every_isolation_control(tmp_path: Path) -> None:
    settings = DockerSettings(image="img@sha256:" + "a" * 64, snapshot_dir=tmp_path / "snap")
    argv = run_args(settings, "box", tmp_path, "run-1", RegistryWorld.REAL)
    joined = " ".join(argv)
    for flag in [
        "--network none",
        "--user 10001:10001",
        "--read-only",
        "--cap-drop ALL",
        "--security-opt no-new-privileges",
        "--memory 512m",
        "--cpus 1.0",
        "--pids-limit 128",
        "/workspace:rw,size=64m",
        "target=/oracle,readonly",
        "target=/snapshot,readonly",
        "--pull never",
        "/log:rw,size=1m,uid=10001,gid=10001,mode=0700,noexec,nosuid",
    ]:
        assert flag in joined
    assert joined.count("type=bind") == 2  # oracle and snapshot only, both read-only
    assert "docker.sock" not in joined
    assert "--privileged" not in argv
    assert argv[-1] == settings.image
