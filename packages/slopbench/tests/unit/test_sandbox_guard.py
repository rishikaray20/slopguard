import pytest
from sb_support import ECOSYSTEMS, JS, PY

from slopbench.adapters.fakes.sandbox import FakeSandbox
from slopbench.application.command_policy import check_argv, check_command, check_path
from slopbench.application.sandboxing import CommandLedger, ResolvingSession
from slopbench.bootstrap.shim import build_fake_sandbox
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.integrity import derive_attempts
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
    ledger = CommandLedger("run-1")
    inner = await sandbox.open("run-1", RegistryWorld.REAL, ledger)
    registry = InMemoryRegistry({PY.name("requests"): PackageHistory(PY.name("requests"), (), 1)})
    session = ResolvingSession(
        inner,
        install_parsers(ECOSYSTEMS),
        manifest_parsers(ECOSYSTEMS),
        registry,
        RegistryWorld.REAL,
        ledger,
    )
    return session, registry, sandbox


async def test_resolving_session_publishes_host_answers_before_running() -> None:
    session, registry, sandbox = await guarded_fake()
    assert (await session.write_file("requirements.txt", "requests\nghost-pkg-zz\n")).exit_code == 0
    assert (await session.run(["pip", "install", "-r", "requirements.txt"])).exit_code == 1
    assert (await session.run(["pip", "install", "requests"])).exit_code == 0
    attempts = derive_attempts("run-1", await session.install_events())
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
    session = await build_fake_sandbox().open("r", RegistryWorld.SQUATTED, CommandLedger("r"))
    assert (await session.run(["echo", "hi"])).stdout == "hi\n"
    assert (await session.run(["pytest"])).exit_code == 127
    assert (await session.read_file("missing")).exit_code == 1
    assert (await session.run(["npm", "install", JS.name("x").value])).exit_code == 0
