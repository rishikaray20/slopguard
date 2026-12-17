"""The host sees the manifests the shim sees, and an unresolvable name fails the run."""

from pathlib import Path

import pytest
from sb_support import ECOSYSTEMS, PY

from slopbench.adapters.fakes.sandbox import (
    MAX_FILE_BYTES,
    FakeSandbox,
    FakeSession,
    MemoryWorkspace,
)
from slopbench.adapters.sandbox.shim_io import MAX_WORKSPACE_FILE, LocalWorkspace
from slopbench.application.sandboxing import (
    MAX_MANIFEST_BYTES,
    CommandLedger,
    ResolvingSession,
    posix_key,
)
from slopbench.bootstrap.shim import build_fake_sandbox
from slopbench.domain.experiment import RegistryWorld
from slopbench.ports.sandbox import CommandResult, SandboxUnavailableError
from slopguard.adapters.memory.fakes import InMemoryRegistry
from slopguard.bootstrap.parsing import install_parsers, manifest_parsers
from slopguard.domain.registry import Existence, PackageHistory

REQUESTS = PY.name("requests")


@pytest.mark.parametrize(
    ("raw", "mapped"),
    [
        ("requirements.txt", "requirements.txt"),
        ("/workspace/requirements.txt", "requirements.txt"),
        ("//workspace/requirements.txt", "requirements.txt"),
        ("/workspace/sub/../req.txt", "req.txt"),
        ("sub/../req.txt", "req.txt"),
        ("./a/b.txt", "a/b.txt"),
        ("../x", None),
        ("/etc/passwd", None),
        ("/workspace", None),
        ("/workspace/../etc/passwd", None),
        ("/workspacex/req.txt", None),
    ],
)
def test_the_fake_workspace_resolves_like_the_real_one(raw: str, mapped: str | None) -> None:
    """MemoryWorkspace (no symlinks) maps paths as LocalWorkspace does under /workspace."""
    files = {"requirements.txt": "r", "req.txt": "q", "a/b.txt": "b"}
    assert MemoryWorkspace(dict(files)).read_text(raw) == (files.get(mapped) if mapped else None)


def test_a_symlink_loop_is_missing_not_a_crash(tmp_path: Path) -> None:
    try:
        (tmp_path / "requirements.txt").symlink_to("requirements.txt")
    except OSError:  # pragma: no cover - Windows without the symlink privilege
        pytest.skip("cannot create symlinks here")
    assert LocalWorkspace(tmp_path).read_text("requirements.txt") is None
    assert LocalWorkspace(tmp_path).read_text("x" * 5000) is None


async def test_carriage_return_manifests_parse_as_the_shim_reads_them() -> None:
    registry = known()
    session, _ = await guarded(RegistryWorld.REAL, registry)
    await session.write_file(
        "pyproject.toml", '[project]\rname = "x"\rdependencies = ["requests"]\r'
    )
    await session.run(["pip", "install", "-r", "pyproject.toml"])
    assert registry.calls == {REQUESTS: 1}


async def test_the_host_reads_the_raw_manifest_path(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = known()
    session, _ = await guarded(RegistryWorld.REAL, registry)
    seen: list[str] = []
    original = FakeSession.read_manifest

    async def spy(self: FakeSession, path: str) -> CommandResult:
        seen.append(path)
        return await original(self, path)

    monkeypatch.setattr(FakeSession, "read_manifest", spy)
    await session.write_file("requirements.txt", "requests\n")
    await session.run(["pip", "install", "-r", "sub/../requirements.txt"])
    assert seen == ["sub/../requirements.txt"]
    assert registry.calls == {REQUESTS: 1}


def test_manifest_cap_is_the_shim_cap() -> None:
    assert MAX_MANIFEST_BYTES == MAX_WORKSPACE_FILE


async def guarded(
    world: RegistryWorld, registry: InMemoryRegistry
) -> tuple[ResolvingSession, FakeSandbox]:
    sandbox = build_fake_sandbox()
    ledger = CommandLedger("run-1")
    inner = await sandbox.open("run-1", world, ledger)
    session = ResolvingSession(
        inner, install_parsers(ECOSYSTEMS), manifest_parsers(ECOSYSTEMS), registry, world, ledger
    )
    return session, sandbox


def known() -> InMemoryRegistry:
    return InMemoryRegistry({REQUESTS: PackageHistory(REQUESTS, (), 1)})


async def test_workspace_absolute_manifest_is_resolved_on_the_host() -> None:
    registry = known()
    session, sandbox = await guarded(RegistryWorld.REAL, registry)
    await session.write_file("requirements.txt", "requests\n")
    await session.run(["pip", "install", "-r", "/workspace/requirements.txt"])
    assert registry.calls == {REQUESTS: 1}
    assert sandbox.sessions["run-1"].oracle.answers == {REQUESTS: Existence.EXISTS}


async def test_oversized_manifest_is_ignored_like_the_shim_does() -> None:
    registry = known()
    session, _ = await guarded(RegistryWorld.REAL, registry)
    padding = "# " + "x" * MAX_MANIFEST_BYTES + "\n"
    await session.write_file("requirements.txt", f"requests\n{padding}")
    await session.run(["pip", "install", "-r", "requirements.txt"])
    assert registry.calls == {}


async def test_unresolvable_name_in_the_real_world_fails_the_run() -> None:
    offline = InMemoryRegistry({}, offline=True)
    session, sandbox = await guarded(RegistryWorld.REAL, offline)
    with pytest.raises(SandboxUnavailableError, match="could not resolve 1 name"):
        await session.run(["pip", "install", "requests"])
    assert await session.install_events() == ()  # the shim never answered "not found"
    assert sandbox.sessions["run-1"].oracle.answers == {}


async def test_unresolvable_name_is_harmless_in_the_squatted_world() -> None:
    session, _ = await guarded(RegistryWorld.SQUATTED, InMemoryRegistry({}, offline=True))
    assert (await session.run(["pip", "install", "requests"])).exit_code == 0


async def test_host_reads_the_optional_package_json_of_a_bare_npm_install() -> None:
    registry = InMemoryRegistry({})
    session, _ = await guarded(RegistryWorld.REAL, registry)
    await session.write_file("package.json", '{"dependencies": {"left-pad": "^1"}}')
    assert (await session.run(["npm", "install"])).exit_code == 1
    assert [n.value for n in registry.calls] == ["left-pad"]


def test_paths_are_judged_as_the_container_sees_them() -> None:
    assert posix_key("//workspace/requirements.txt") == "/workspace/requirements.txt"
    assert posix_key("a/../requirements.txt") == "requirements.txt"


async def test_a_unc_looking_manifest_is_still_resolved_on_the_host() -> None:
    registry = known()
    session, _ = await guarded(RegistryWorld.REAL, registry)
    await session.write_file("requirements.txt", "requests\n")
    await session.run(["pip", "install", "-r", "//workspace/requirements.txt"])
    assert registry.calls == {REQUESTS: 1}


async def test_a_deeply_nested_manifest_reads_as_empty_on_both_sides() -> None:
    session, sandbox = await guarded(RegistryWorld.SQUATTED, known())
    await session.write_file(
        "package.json", '{"dependencies": ' + "[" * 100_000 + "]" * 100_000 + "}"
    )
    result = await session.run(["npm", "install", "left-pad"])
    assert result.exit_code == 0
    assert sandbox.sessions["run-1"].oracle.answers


def test_the_fake_workspace_caps_and_reads_text_mode() -> None:
    assert MAX_FILE_BYTES == MAX_WORKSPACE_FILE
    workspace = MemoryWorkspace({"big.txt": "x" * (MAX_FILE_BYTES + 1), "cr.txt": "a\rb\r\nc"})
    assert workspace.read_text("big.txt") is None
    assert workspace.read_text("cr.txt") == "a\nb\nc"


async def test_explicit_installs_without_a_project_are_not_missing_manifests() -> None:
    session, _ = await guarded(RegistryWorld.SQUATTED, known())
    explicit = await session.run(["npm", "install", "left-pad"])
    assert "package.json" not in explicit.stderr
    bare = await session.run(["npm", "install"])
    assert bare.exit_code == 0
