"""In-process fake sandbox: runs the real InstallHandler against an in-memory workspace.

Used by every test and by the offline end-to-end pipeline. It executes nothing: install
commands go to the shim logic, a few read-only utilities are simulated, everything else
answers "not available".
"""

import posixpath
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.observations import InstallAttempt
from slopbench.ports.sandbox import CommandResult, InstallHandler, ShimContext
from slopguard.domain.commands import program_name
from slopguard.domain.names import PackageName
from slopguard.domain.registry import Existence

MAX_FILE_BYTES = 1024 * 1024  # LocalWorkspace's MAX_WORKSPACE_FILE (a test keeps them equal)
INSTALLERS = frozenset({"pip", "pip3", "python", "python3", "uv", "npm", "npx", "yarn", "pnpm"})


@dataclass
class MemoryWorkspace:
    files: dict[str, str] = field(default_factory=dict)

    def read_text(self, relative_path: str) -> str | None:
        """Resolve like LocalWorkspace (relative or /workspace-absolute; no symlinks here)."""
        # normpath keeps a leading "//"; the real filesystem treats it as "/"
        joined = "/" + posixpath.normpath(posixpath.join("/workspace", relative_path)).lstrip("/")
        if not joined.startswith("/workspace/"):
            return None
        text = self.files.get(joined.removeprefix("/workspace/"))
        if text is None or len(text.encode("utf-8")) > MAX_FILE_BYTES:
            return None  # LocalWorkspace's cap
        # LocalWorkspace reads in text mode: universal newlines
        return text.replace("\r\n", "\n").replace("\r", "\n")


@dataclass
class MemoryInstallLog:
    attempts: list[InstallAttempt] = field(default_factory=list)

    def previous(self) -> Sequence[InstallAttempt]:
        return list(self.attempts)

    def append(self, attempt: InstallAttempt) -> None:
        self.attempts.append(attempt)


@dataclass
class MemoryOracle:
    answers: dict[PackageName, Existence] = field(default_factory=dict)

    def existence(self, name: PackageName) -> Existence:
        return self.answers.get(name, Existence.UNKNOWN)

    def record(self, answers: Mapping[PackageName, Existence]) -> None:
        self.answers.update(answers)


class FakeSession:
    """Implements SandboxSession and OracleWriter."""

    def __init__(self, shim: InstallHandler, context: ShimContext, state: "FakeState") -> None:
        self._shim = shim
        self._context = context
        self._state = state

    def record(self, answers: Mapping[PackageName, Existence]) -> None:
        self._state.oracle.record(answers)

    async def write_file(self, path: str, content: str) -> CommandResult:
        self._state.workspace.files[path] = content
        return CommandResult(0, "", "")

    async def read_file(self, path: str) -> CommandResult:
        text = self._state.workspace.read_text(path)
        return (
            CommandResult(0, text, "")
            if text is not None
            else CommandResult(1, "", f"cat: {path}: No such file or directory")
        )

    async def read_manifest(self, path: str) -> CommandResult:
        return await self.read_file(path)  # the fake shim looks the raw path up the same way

    async def run(self, argv: Sequence[str]) -> CommandResult:
        program = program_name(argv[0])
        if program in INSTALLERS:
            reply = self._shim.handle(argv, self._context)
            return CommandResult(reply.exit_code, reply.stdout, reply.stderr)
        if program == "ls":
            return CommandResult(0, "\n".join(sorted(self._state.workspace.files)) + "\n", "")
        if program == "echo":
            return CommandResult(0, " ".join(argv[1:]) + "\n", "")
        return CommandResult(127, "", f"{program}: not available in the fake sandbox")

    async def install_attempts(self) -> Sequence[InstallAttempt]:
        return self._state.log.previous()

    async def close(self) -> None:
        self._state.closed = True


@dataclass
class FakeState:
    workspace: MemoryWorkspace = field(default_factory=MemoryWorkspace)
    log: MemoryInstallLog = field(default_factory=MemoryInstallLog)
    oracle: MemoryOracle = field(default_factory=MemoryOracle)
    closed: bool = False


type ShimFactory = Callable[["FakeState"], InstallHandler]


class FakeSandbox:
    """Implements Sandbox. ``build_shim`` wires a InstallHandler to one run's in-memory state."""

    def __init__(self, build_shim: ShimFactory) -> None:
        self._build_shim = build_shim
        self.sessions: dict[str, FakeState] = {}

    async def open(self, run_id: str, world: RegistryWorld) -> FakeSession:
        state = FakeState()
        self.sessions[run_id] = state
        return FakeSession(self._build_shim(state), ShimContext(run_id, world), state)
