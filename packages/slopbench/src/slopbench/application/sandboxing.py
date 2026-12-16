"""Host-side guard around a sandbox session (ADR 0003).

Every model-proposed action passes through here: commands are allow-listed, paths confined to
the workspace, and the package names an install command mentions are resolved on the host
(cached registry lookups) and published to the sandbox's read-only oracle *before* the
command runs. So the shim inside the network-less sandbox can answer like the real registry
without network access.
"""

import asyncio
from collections.abc import Sequence

from slopbench.application.command_policy import check_argv, check_path
from slopbench.domain.observations import InstallAttempt
from slopbench.ports.sandbox import CommandResult, OracleWriter, SandboxSession
from slopguard.domain.package import PackageRef, Requirement
from slopguard.ports.parsing import InstallCommandParser, InstallRequest, ManifestParser
from slopguard.ports.registry import NameExistence


class ResolvingSession:
    """Implements SandboxSession by wrapping another session."""

    def __init__(
        self,
        inner: SandboxSession,
        parsers: Sequence[InstallCommandParser],
        manifests: Sequence[ManifestParser],
        existence: NameExistence,
        oracle: OracleWriter,
    ) -> None:
        self._inner = inner
        self._parsers = parsers
        self._manifests = manifests
        self._existence = existence
        self._oracle = oracle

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
        self._oracle.record(dict(zip(names, answers, strict=True)))

    async def _manifest_requirements(self, request: InstallRequest) -> list[Requirement]:
        found: list[Requirement] = []
        for path in request.manifest_files:
            safe = check_path(path)
            parser = next((m for m in self._manifests if m.handles(path)), None)
            if safe is None or parser is None:
                continue
            content = await self._inner.read_file(safe)
            if content.exit_code == 0:
                found.extend(parser.parse(safe, content.stdout).requirements)
        return found
