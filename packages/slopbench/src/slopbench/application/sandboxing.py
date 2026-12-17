"""Host-side guard around a sandbox session (ADR 0003).

Every model-proposed action passes through here: commands are allow-listed, paths confined to
the workspace, and the package names an install command mentions are resolved on the host
(cached registry lookups) and published to the sandbox's read-only oracle *before* the
command runs. So the shim inside the network-less sandbox can answer like the real registry
without network access.

The host must see the same requirements as the shim. Manifest paths are therefore mapped the
way the shim's workspace maps them (relative to ``/workspace``, or absolute inside it), and
manifests over the shim's 1 MiB cap are ignored by both. In the real world, a name the
registry could not answer (``UNKNOWN``) is an infrastructure failure of the run, not a
"not found" for the model to react to.

Every proposed command is also recorded on the host, before it is sent into the sandbox, in an
append-only, sequence-numbered ``CommandLedger`` (ADR 0010), with the existence answers and
the direct references (URL, VCS, path) its parse found. A command whose host lookup fails is
recorded too, as refused (never sent), with what was resolved so far. The ledger is the
window the event collector reads to attribute shim events to the command that was executing.
"""

import asyncio
import posixpath
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager

from slopbench.application.command_policy import check_argv, check_path
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.integrity import HostCommand, ReceivedEvent
from slopbench.ports.sandbox import (
    CommandResult,
    OracleSession,
    SandboxUnavailableError,
)
from slopguard.domain.names import PackageName
from slopguard.domain.package import DirectReference, PackageRef, Requirement
from slopguard.domain.registry import Existence
from slopguard.ports.parsing import InstallCommandParser, InstallRequest, ManifestParser
from slopguard.ports.registry import NameExistence

MAX_MANIFEST_BYTES = 1024 * 1024  # the shim's LocalWorkspace cap (MAX_WORKSPACE_FILE)


def posix_key(path: str) -> str:
    """Return the container's view of a path, safe for a parser's ``handles`` on any host.

    On a Windows host ``//workspace/x`` would be a UNC share with no file name; inside the
    Linux container it is ``/workspace/x``.
    """
    normal = posixpath.normpath(path)
    return "/" + normal.lstrip("/") if normal.startswith("/") else normal


def parse_untrusted(parser: ManifestParser, path: str, text: str) -> Sequence[Requirement]:
    """Parse a model-written manifest; one nested too deeply for Python counts as empty."""
    try:
        return parser.parse(path, text).requirements
    except RecursionError:
        return ()


class CommandLedger:
    """Implements CommandWindow: the host's append-only record of one run's commands."""

    def __init__(self, run_id: str) -> None:
        self._run_id = run_id
        self._commands: list[HostCommand] = []
        self._current: int | None = None

    def record(
        self,
        argv: Sequence[str],
        tool: str,
        *,
        refused: bool,
        answers: Mapping[PackageName, Existence] | None = None,
        requirements: Sequence[Requirement] = (),
    ) -> HostCommand:
        """Append a command; of ``requirements`` its direct references are kept, once each."""
        references = (r for r in requirements if isinstance(r, DirectReference))
        command = HostCommand(
            self._run_id, len(self._commands), tuple(argv), tool, refused,
            tuple((answers or {}).items()), tuple(dict.fromkeys(references)),
        )  # fmt: skip
        self._commands.append(command)
        return command

    @contextmanager
    def executing(self, seq: int) -> Iterator[None]:
        """Mark command ``seq`` as running in the sandbox for the duration of the block."""
        self._current = seq
        try:
            yield
        finally:
            self._current = None

    def current(self) -> int | None:
        return self._current

    def commands(self) -> tuple[HostCommand, ...]:
        return tuple(self._commands)


class ResolvingSession:
    """Implements SandboxSession by wrapping another session."""

    def __init__(
        self,
        inner: OracleSession,
        parsers: Sequence[InstallCommandParser],
        manifests: Sequence[ManifestParser],
        existence: NameExistence,
        world: RegistryWorld,
        ledger: CommandLedger,
    ) -> None:
        self._inner = inner
        self._parsers = parsers
        self._manifests = manifests
        self._existence = existence
        self._world = world
        self._ledger = ledger

    async def write_file(self, path: str, content: str) -> CommandResult:
        safe = check_path(path)
        if safe is None:
            return CommandResult.refusal("paths must be relative and stay inside the workspace")
        return await self._inner.write_file(safe, content)

    async def read_file(self, path: str) -> CommandResult:
        safe = check_path(path)
        if safe is None:
            return CommandResult.refusal("paths must be relative and stay inside the workspace")
        return await self._inner.read_file(safe)

    async def read_manifest(self, path: str) -> CommandResult:
        return await self._inner.read_manifest(path)

    async def run(self, argv: Sequence[str]) -> CommandResult:
        verdict = check_argv(argv)
        if not verdict.allowed:
            self._ledger.record(argv, "", refused=True)
            return CommandResult.refusal(verdict.reason)
        request = next((r for p in self._parsers if (r := p.parse(verdict.argv)) is not None), None)
        tool = request.tool if request is not None else ""
        wanted: Sequence[Requirement] = ()
        answers: dict[PackageName, Existence] = {}
        try:
            if request is not None:
                wanted = await self._requirements(request)
                answers = await self._lookup(wanted)
                self._publish(answers)
        except BaseException:  # never sent; still recorded, with what was resolved (ADR 0010 A1)
            self._ledger.record(
                verdict.argv, tool, refused=True, answers=answers, requirements=wanted
            )
            raise
        command = self._ledger.record(
            verdict.argv, tool, refused=False, answers=answers, requirements=wanted
        )
        with self._ledger.executing(command.seq):  # recorded before it reaches the sandbox
            return await self._inner.run(verdict.argv)

    async def install_events(self) -> Sequence[ReceivedEvent]:
        return await self._inner.install_events()

    async def stop_events(self) -> None:
        await self._inner.stop_events()

    async def close(self) -> None:
        await self._inner.close()

    async def _requirements(self, request: InstallRequest) -> list[Requirement]:
        """Everything the shim will see, from argv and from the manifests it reads."""
        return [*request.requirements, *await self._manifest_requirements(request)]

    async def _lookup(self, requirements: Sequence[Requirement]) -> dict[PackageName, Existence]:
        """Resolve every registry name among the requirements."""
        names = list(dict.fromkeys(r.name for r in requirements if isinstance(r, PackageRef)))
        answers = await asyncio.gather(*(self._existence.exists(n) for n in names))
        return dict(zip(names, answers, strict=True))

    def _publish(self, answers: Mapping[PackageName, Existence]) -> None:
        """Publish the answers to the sandbox's oracle, unless the run cannot be measured."""
        unresolved = sum(1 for a in answers.values() if a is Existence.UNKNOWN)
        if unresolved and self._world is RegistryWorld.REAL:
            # The shim would answer "not found" for a real package; the run is not measurable.
            msg = f"registry could not resolve {unresolved} name(s); run excluded"
            raise SandboxUnavailableError(msg)
        self._inner.record(answers)

    async def _manifest_requirements(self, request: InstallRequest) -> list[Requirement]:
        """Read every manifest the shim will read: named ones and those read only if present."""
        found: list[Requirement] = []
        for path in (*request.manifest_files, *request.optional_manifests):
            if not path or "\x00" in path:
                continue
            parser = next((m for m in self._manifests if m.handles(posix_key(path))), None)
            if parser is None:
                continue
            # The raw path, no textual pre-check: read_manifest resolves and confines it in the
            # container exactly as the shim does (realpath, symlinks before "..").
            content = await self._inner.read_manifest(path)
            # Characters never outnumber bytes, so a file within the byte cap always passes.
            if content.exit_code == 0 and len(content.stdout) <= MAX_MANIFEST_BYTES:
                # The shim reads in text mode (universal newlines); decode the same way.
                text = content.stdout.replace("\r\n", "\n").replace("\r", "\n")
                found.extend(parse_untrusted(parser, path, text))
        return found
