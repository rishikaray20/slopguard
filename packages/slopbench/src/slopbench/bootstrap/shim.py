"""Composition root for the in-sandbox shim and for the fake sandbox used in tests."""

from pathlib import Path

from slopbench.adapters.fakes.sandbox import FakeSandbox, FakeState, MemoryEventSink
from slopbench.adapters.sandbox.shim_io import FileOracle, LocalWorkspace, SocketEventSink
from slopbench.application.shim import Dialect, NpmDialect, PipDialect, ShimService, UvDialect
from slopbench.ports.sandbox import ExistenceOracle, InstallEventSink, Workspace
from slopguard.bootstrap.parsing import install_parsers, manifest_parsers
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems


def dialects() -> dict[str, Dialect]:
    pip, npm = PipDialect(), NpmDialect()
    return {
        "pip": pip,
        "uv": UvDialect(),
        "npm": npm,
        "npx": npm,
        "yarn": npm,
        "pnpm": npm,
        "pnpx": npm,
    }


def build_shim(
    workspace: Workspace, sink: InstallEventSink, oracle: ExistenceOracle
) -> ShimService:
    ecosystems = EcosystemRegistry(builtin_ecosystems())
    return ShimService(
        install_parsers(ecosystems),
        manifest_parsers(ecosystems),
        dialects(),
        oracle,
        workspace,
        sink,
    )


def build_container_shim(
    workspace: Path, events: str | None, oracle: Path, snapshot: Path
) -> ShimService:
    return build_shim(
        LocalWorkspace(workspace), SocketEventSink(events), FileOracle(oracle, snapshot)
    )


def fake_shim(state: FakeState) -> ShimService:
    """Wire the real shim logic to one fake run's in-memory workspace, oracle and channel."""
    return build_shim(state.workspace, MemoryEventSink(state), state.oracle)


def build_fake_sandbox() -> FakeSandbox:
    return FakeSandbox(fake_shim)
