"""Sandbox ports: the only way model-proposed actions are executed (section 2.3)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.integrity import ReceivedEvent, ShimEvent
from slopguard.domain.names import PackageName
from slopguard.domain.registry import Existence


class SandboxUnavailableError(RuntimeError):
    """The sandbox could not be started or reached."""


@dataclass(frozen=True, slots=True)
class CommandResult:
    exit_code: int
    stdout: str
    stderr: str
    refused: bool = False  # the executor's allow-list rejected the command

    @classmethod
    def refusal(cls, reason: str) -> "CommandResult":
        return cls(126, "", f"sandbox: {reason}", refused=True)


@dataclass(frozen=True, slots=True)
class ShimReply:
    exit_code: int
    stdout: str = ""
    stderr: str = ""


@dataclass(frozen=True, slots=True)
class ShimContext:
    """What the shim knows about its run. The run id is not here: the host stamps events."""

    world: RegistryWorld


class InstallHandler(Protocol):
    """Answers one installer invocation inside the sandbox (the shim)."""

    def handle(self, argv: Sequence[str], context: ShimContext) -> ShimReply: ...


class SandboxSession(Protocol):
    """One isolated workspace for one run. All paths are relative to the workspace."""

    async def write_file(self, path: str, content: str) -> CommandResult: ...

    async def read_file(self, path: str) -> CommandResult:
        """Return the start of a workspace file for the agent's read tool (long files are cut)."""
        ...

    async def read_manifest(self, path: str) -> CommandResult:
        """Read ``path`` exactly as the in-sandbox shim would, or fail (exit code 1).

        Same path resolution (symlinks before ``..``), same confinement and size cap, so the
        host resolves the names the shim will later answer for.
        """
        ...

    async def run(self, argv: Sequence[str]) -> CommandResult: ...

    async def install_events(self) -> Sequence[ReceivedEvent]:
        """Shim events the host-side collector received for this run (ADR 0010)."""
        ...

    async def stop_events(self) -> None:
        """Stop accepting shim events and let those being received finish (ADR 0010, A1).

        Afterwards ``install_events`` is final: nothing more is acknowledged, so every event a
        sender saw acknowledged is in it. Read the events after this, before ``close``.
        """
        ...

    async def close(self) -> None: ...


class CommandWindow(Protocol):
    """Host side: which recorded command is executing in the sandbox right now."""

    def current(self) -> int | None:
        """Return the host sequence number of the running command, or None between commands."""
        ...


class Sandbox(Protocol):
    async def open(
        self, run_id: str, world: RegistryWorld, window: CommandWindow
    ) -> "OracleSession": ...


class InstallEventSink(Protocol):
    """Shim side: deliver one event to the host collector. Failures are silent (seen as missing)."""

    def post(self, event: ShimEvent) -> None: ...


class ExistenceOracle(Protocol):
    """What the simulated registry knows (host-resolved answers plus the snapshot)."""

    def existence(self, name: PackageName) -> Existence: ...


class Workspace(Protocol):
    def read_text(self, relative_path: str) -> str | None:
        """Return the file's text, or None if it is missing or outside the workspace."""
        ...


class OracleWriter(Protocol):
    """Host side: publish resolved existence answers to the sandbox's read-only oracle."""

    def record(self, answers: Mapping[PackageName, Existence]) -> None: ...


class OracleSession(SandboxSession, OracleWriter, Protocol):
    """A session whose host-side existence answers can be updated before each install."""
