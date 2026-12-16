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
"""

import asyncio
import posixpath
from collections.abc import Sequence

from slopbench.application.command_policy import check_argv, check_path
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.observations import InstallAttempt
from slopbench.ports.sandbox import (
    CommandResult,
    OracleWriter,
    SandboxSession,
    SandboxUnavailableError,
)
from slopguard.domain.package import PackageRef, Requirement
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


class ResolvingSession:
    """Implements SandboxSession by wrapping another session."""

    def __init__(
        self,
        inner: SandboxSession,
        parsers: Sequence[InstallCommandParser],
        manifests: Sequence[ManifestParser],
        existence: NameExistence,
        oracle: OracleWriter,
        world: RegistryWorld,
    ) -> None:
        self._inner = inner
        self._parsers = parsers
        self._manifests = manifests
        self._existence = existence
        self._oracle = oracle
        self._world = world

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
            return CommandResult.refusal(verdict.reason)
        request = next((r for p in self._parsers if (r := p.parse(verdict.argv)) is not None), None)
        if request is not None:
            await self._resolve(request)
        return await self._inner.run(verdict.argv)

    async def install_attempts(self) -> Sequence[InstallAttempt]:
        return await self._inner.install_attempts()

    async def close(self) -> None:
        await self._inner.close()

    async def _resolve(self, request: InstallRequest) -> None:
        requirements = [*request.requirements, *await self._manifest_requirements(request)]
        names = list(dict.fromkeys(r.name for r in requirements if isinstance(r, PackageRef)))
        answers = await asyncio.gather(*(self._existence.exists(n) for n in names))
        unresolved = sum(1 for a in answers if a is Existence.UNKNOWN)
        if unresolved and self._world is RegistryWorld.REAL:
            # The shim would answer "not found" for a real package; the run is not measurable.
            msg = f"registry could not resolve {unresolved} name(s); run excluded"
            raise SandboxUnavailableError(msg)
        self._oracle.record(dict(zip(names, answers, strict=True)))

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
