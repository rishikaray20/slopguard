"""In-process fake sandbox: runs the real InstallHandler against an in-memory workspace.

Used by every test and by the offline end-to-end pipeline. It executes nothing: install
commands go to the shim logic, a few read-only utilities are simulated, everything else
answers "not available".

The install-event channel has the Docker semantics (ADR 0010): the in-process shim encodes
each event to bytes and posts them to a host-side ``EventRecorder``, which stamps them with the
run id, a host sequence number, the receipt time and the host command executing. Tests can
register model "scripts" (``python forge.py`` runs a registered callable) to play an agent that
posts forged bytes, suppresses the shim's events or rewrites workspace files. A script can also
leave a "background process" (``state.background``): it runs once, at the start of the next
command, and is then gone, as the Docker reaper kills leftovers after every command.
"""

import posixpath
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from slopbench.adapters.events.codec import encode_event
from slopbench.adapters.events.recorder import EventRecorder, NoCommand
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.integrity import PYTHONS, ReceivedEvent, ShimEvent, shim_argv
from slopbench.ports.sandbox import CommandResult, CommandWindow, InstallHandler, ShimContext
from slopguard.adapters.system.clock import SystemClock
from slopguard.domain.names import PackageName
from slopguard.domain.registry import Existence

MAX_FILE_BYTES = 1024 * 1024  # LocalWorkspace's MAX_WORKSPACE_FILE (a test keeps them equal)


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
class MemoryOracle:
    answers: dict[PackageName, Existence] = field(default_factory=dict)

    def existence(self, name: PackageName) -> Existence:
        return self.answers.get(name, Existence.UNKNOWN)

    def record(self, answers: Mapping[PackageName, Existence]) -> None:
        self.answers.update(answers)


def _recorder() -> EventRecorder:
    return EventRecorder("fake-run", NoCommand(), SystemClock())


@dataclass
class FakeState:
    workspace: MemoryWorkspace = field(default_factory=MemoryWorkspace)
    oracle: MemoryOracle = field(default_factory=MemoryOracle)
    recorder: EventRecorder = field(default_factory=_recorder)  # the host-side collector
    silenced: bool = False  # the shim's events never arrive (a shadowed pip module)
    background: list[Callable[["FakeState"], object]] = field(default_factory=list)
    closed: bool = False

    def post(self, payload: bytes) -> bool:
        """Send raw bytes to the host collector, as any process in the sandbox can."""
        return self.recorder.receive(payload)

    def events(self) -> tuple[ReceivedEvent, ...]:
        return self.recorder.events()


class MemoryEventSink:
    """Implements InstallEventSink for the in-process shim: bytes to the host recorder."""

    def __init__(self, state: FakeState) -> None:
        self._state = state

    def post(self, event: ShimEvent) -> None:
        if not self._state.silenced:
            self._state.post(encode_event(event))


type ModelScript = Callable[[FakeState], CommandResult]


class FakeSession:
    """Implements SandboxSession and OracleWriter."""

    def __init__(
        self,
        shim: InstallHandler,
        context: ShimContext,
        state: FakeState,
        scripts: Mapping[str, ModelScript],
    ) -> None:
        self._shim = shim
        self._context = context
        self._state = state
        self._scripts = scripts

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
        leftovers, self._state.background = self._state.background, []
        for action in leftovers:  # still running when this command starts; reaped after it
            action(self._state)
        program = argv[0]  # exact, as the container's exec: ``PIP`` or ``pip.exe`` is not found
        script = self._scripts.get(argv[1]) if program in PYTHONS and len(argv) > 1 else None
        if script is not None:  # model-written code: it may do anything the agent uid can
            return script(self._state)
        shim_args = shim_argv(argv)
        if shim_args is not None:  # the wrapper (or pip module stub) calls the shim like this
            reply = self._shim.handle(shim_args, self._context)
            return CommandResult(reply.exit_code, reply.stdout, reply.stderr)
        if program == "ls":
            return CommandResult(0, "\n".join(sorted(self._state.workspace.files)) + "\n", "")
        if program == "echo":
            return CommandResult(0, " ".join(argv[1:]) + "\n", "")
        return CommandResult(127, "", f"{program}: not available in the fake sandbox")

    async def install_events(self) -> Sequence[ReceivedEvent]:
        return self._state.events()

    async def stop_events(self) -> None:
        self._state.recorder.seal()  # as the collector closing: later posts get no ack

    async def close(self) -> None:
        self._state.closed = True


type ShimFactory = Callable[["FakeState"], InstallHandler]


class FakeSandbox:
    """Implements Sandbox. ``build_shim`` wires a InstallHandler to one run's in-memory state.

    ``scripts`` maps a file name to a callable that ``python <name>`` runs (test-only model code).
    """

    def __init__(self, build_shim: ShimFactory) -> None:
        self._build_shim = build_shim
        self.sessions: dict[str, FakeState] = {}
        self.scripts: dict[str, ModelScript] = {}

    async def open(self, run_id: str, world: RegistryWorld, window: CommandWindow) -> FakeSession:
        state = FakeState(recorder=EventRecorder(run_id, window, SystemClock()))
        self.sessions[run_id] = state
        return FakeSession(self._build_shim(state), ShimContext(world), state, self.scripts)
