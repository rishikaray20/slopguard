"""Composition root for the in-sandbox shim and for the fake sandbox used in tests."""

from pathlib import Path

from slopbench.adapters.fakes.sandbox import FakeSandbox, FakeState
from slopbench.adapters.sandbox.shim_io import FileOracle, JsonlInstallLog, LocalWorkspace
from slopbench.application.shim import Dialect, NpmDialect, PipDialect, ShimService
from slopbench.ports.sandbox import ExistenceOracle, InstallLog, Workspace
from slopguard.bootstrap.parsing import install_parsers, manifest_parsers
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems


def dialects() -> dict[str, Dialect]:
    pip, npm = PipDialect(), NpmDialect()
    return {"pip": pip, "uv": pip, "npm": npm, "npx": npm, "yarn": npm, "pnpm": npm, "pnpx": npm}


def build_shim(workspace: Workspace, log: InstallLog, oracle: ExistenceOracle) -> ShimService:
    ecosystems = EcosystemRegistry(builtin_ecosystems())
    return ShimService(
        install_parsers(ecosystems),
        manifest_parsers(ecosystems),
        dialects(),
        oracle,
        workspace,
        log,
    )


def build_container_shim(workspace: Path, log: Path, oracle: Path, snapshot: Path) -> ShimService:
    return build_shim(LocalWorkspace(workspace), JsonlInstallLog(log), FileOracle(oracle, snapshot))


def build_fake_sandbox() -> FakeSandbox:
    def shim_for(state: FakeState) -> ShimService:
        return build_shim(state.workspace, state.log, state.oracle)

    return FakeSandbox(shim_for)
