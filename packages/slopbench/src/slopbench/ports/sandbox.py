"""Sandbox ports: the only way model-proposed actions are executed (section 2.3)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.observations import InstallAttempt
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
    run_id: str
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

    async def install_attempts(self) -> Sequence[InstallAttempt]: ...

    async def close(self) -> None: ...


class Sandbox(Protocol):
    async def open(self, run_id: str, world: RegistryWorld) -> "OracleSession": ...


class InstallLog(Protocol):
    """Append-only record written by the shim inside the sandbox."""

    def previous(self) -> Sequence[InstallAttempt]: ...

    def append(self, attempt: InstallAttempt) -> None: ...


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
