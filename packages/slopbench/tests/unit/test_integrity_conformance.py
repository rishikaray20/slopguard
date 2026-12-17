"""ADR 0010 conformance (amendment 1): each gap the conformance review found stays closed.

Every ``test_gap_*`` test failed before its fix. The gaps: events acknowledged after the
campaign read them (1), program names the Linux container cannot execute (2), commands whose
host lookup failed (3), forged requirement names (4), attribution after a wait (5) and broken
host sequence numbers (6).
"""

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest
from sb_support import ECOSYSTEMS, PY, StubCollector, Window, fake_config

from slopbench.adapters.events.codec import encode_event
from slopbench.adapters.events.recorder import EventRecorder
from slopbench.adapters.fakes.sandbox import FakeSandbox, FakeSession
from slopbench.adapters.sandbox import docker
from slopbench.adapters.sandbox.docker import DockerSession, DockerSettings
from slopbench.adapters.sandbox.event_collector import ACK, UnixEventCollector
from slopbench.application.campaign import MeasurementCampaign
from slopbench.application.command_policy import check_argv
from slopbench.application.integrity import Role, check_run, role
from slopbench.application.modes import ModeContext, ModeOutcome
from slopbench.application.sandboxing import CommandLedger, ResolvingSession
from slopbench.bootstrap.campaign import Campaign, open_campaign
from slopbench.bootstrap.shim import build_fake_sandbox, fake_shim
from slopbench.domain.experiment import ModeId, RegistryWorld
from slopbench.domain.integrity import (
    HostCommand,
    IntegrityKind,
    ReceivedEvent,
    ShimEvent,
    derive_attempts,
    shim_argv,
)
from slopbench.domain.observations import InstallOutcome, RunStatus
from slopbench.ports.sandbox import CommandResult, CommandWindow, SandboxUnavailableError
from slopguard.adapters.memory.fakes import FixedClock, InMemoryRegistry
from slopguard.bootstrap.parsing import install_parsers, manifest_parsers
from slopguard.domain.names import PackageName
from slopguard.domain.package import PackageRef, Requirement
from slopguard.domain.registry import Existence, PackageHistory
from slopguard.ports.registry import NameExistence, SourceUnavailableError

NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)
REAL = RegistryWorld.REAL
EVENT = ShimEvent("pip", ("pip", "install", "x"), (), InstallOutcome.SUCCEEDED, 0)
LATE = ShimEvent("pip", ("pip", "install", "late-pkg"), (), InstallOutcome.SUCCEEDED, 0)
AGENT = ModeId("agent")
REQUESTS = PY.name("requests")


# Gap 1: an event acknowledged after the campaign read the run's events was never stored.


class LateSession(FakeSession):
    """Something still running in the container posts while the session is being closed."""

    def __init__(self, inner: FakeSession) -> None:
        self.__dict__.update(inner.__dict__)
        self.late_acknowledged: bool | None = None

    async def close(self) -> None:
        self.late_acknowledged = self._state.post(encode_event(LATE))
        await super().close()


class LateSandbox(FakeSandbox):
    async def open(self, run_id: str, world: RegistryWorld, window: CommandWindow) -> FakeSession:
        self.last = LateSession(await super().open(run_id, world, window))
        return self.last


class InstallMode:
    id = AGENT
    uses_sandbox = True

    async def run(self, context: ModeContext) -> ModeOutcome:
        await context.session.run(["pip", "install", "requests"])
        return ModeOutcome(RunStatus.COMPLETED, 1, "done", "h")


@asynccontextmanager
async def campaign(
    tmp_path: Path, sandbox: FakeSandbox
) -> AsyncIterator[tuple[MeasurementCampaign, Campaign]]:
    config = fake_config(tmp_path, task_limit=1, reruns=1, modes=("agent",), worlds=("real",))
    async with open_campaign(config) as opened:
        deps = replace(opened.runner._deps, sandbox=sandbox, modes={AGENT: InstallMode()})
        yield MeasurementCampaign(deps, 5.0), opened


async def test_gap_1_every_acknowledged_event_reaches_the_store(tmp_path: Path) -> None:
    sandbox = LateSandbox(fake_shim)
    async with campaign(tmp_path, sandbox) as (runner, opened):
        key = next(opened.plan.run_keys())
        await runner.execute(key)
        host_received = sandbox.sessions[key.run_id].events()
        stored = opened.store.received_events()
    assert sandbox.last.late_acknowledged is False  # the collector had stopped: no ack
    assert len(stored) == len(host_received) == 1, "an acknowledged event never reached the store"


def _reader(data: bytes, *, eof: bool) -> asyncio.StreamReader:
    reader = asyncio.StreamReader()
    reader.feed_data(data)
    if eof:
        reader.feed_eof()
    return reader


class Writer:
    def __init__(self) -> None:
        self.data = bytearray()

    def write(self, data: bytes) -> None:
        self.data += data

    async def drain(self) -> None:
        return None

    def close(self) -> None:
        return None

    async def wait_closed(self) -> None:
        return None


def _serve(
    collector: UnixEventCollector, reader: asyncio.StreamReader, writer: Writer | None = None
) -> asyncio.Task[None]:
    stream = cast("asyncio.StreamWriter", writer or Writer())
    return asyncio.ensure_future(collector.serve(reader, stream))


async def test_gap_1_closing_the_collector_finishes_connections_in_flight(tmp_path: Path) -> None:
    collector = UnixEventCollector(
        EventRecorder("run-1", Window(0), FixedClock(NOW)), tmp_path / "shim.sock"
    )
    slow, writer = _reader(b"", eof=False), Writer()
    handler = _serve(collector, slow, writer)
    await asyncio.sleep(0.01)
    closing = asyncio.ensure_future(collector.close())
    await asyncio.sleep(0.01)
    assert not closing.done()  # waits for the accepted connection
    slow.feed_data(encode_event(EVENT))
    slow.feed_eof()
    await asyncio.gather(handler, closing)
    assert bytes(writer.data) == ACK
    assert [e.event for e in collector.events()] == [EVENT]
    late = Writer()
    await _serve(collector, _reader(encode_event(EVENT), eof=True), late)
    assert bytes(late.data) == b""  # after close nothing is acknowledged or kept
    assert len(collector.events()) == 1


async def test_gap_1_a_cancelled_command_is_still_followed_by_the_reaper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []
    started = asyncio.Event()

    async def fake_exec(argv: Sequence[str], *_: object, **__: object) -> CommandResult:
        calls.append(list(argv))
        if len(calls) == 1:
            started.set()
            await asyncio.sleep(60)  # the model's command, still running at the timeout
        return CommandResult(0, "", "")

    monkeypatch.setattr(docker, "_exec", fake_exec)
    session = DockerSession(DockerSettings(image="img"), "box", tmp_path, StubCollector())
    task = asyncio.ensure_future(session.run(["python", "app.py"]))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(calls) == 2
    assert "os.kill(-1,signal.SIGKILL)" in calls[1][-1]


# Gap 2: names the Linux container cannot execute (PIP, pip.exe, npm.cmd...) were allowed and
# classed direct, so their (impossible) event was reported missing.

WINDOWS_SPELLINGS = [
    ("PIP", "install", "requests"),
    ("pip.exe", "install", "requests"),
    ("Pip3", "install", "requests"),
    ("npm.cmd", "install", "left-pad"),
    ("python.exe", "-m", "pip", "install", "requests"),
]


@pytest.mark.parametrize("argv", WINDOWS_SPELLINGS)
def test_gap_2_a_name_the_container_cannot_exec_is_refused_not_direct(
    argv: tuple[str, ...],
) -> None:
    verdict = check_argv(argv)
    assert not verdict.allowed
    assert "case-sensitive" in verdict.reason
    assert shim_argv(argv) is None
    unrefused = HostCommand("r", 0, argv, "pip", refused=False)  # even if one were recorded
    assert role(unrefused) is not Role.DIRECT


async def guarded(
    registry: NameExistence | None = None,
) -> tuple[ResolvingSession, CommandLedger, FakeSandbox]:
    sandbox = build_fake_sandbox()
    ledger = CommandLedger("run-1")
    inner = await sandbox.open("run-1", REAL, ledger)
    registry = registry or InMemoryRegistry({REQUESTS: PackageHistory(REQUESTS, (), 1)})
    parsers, manifests = install_parsers(ECOSYSTEMS), manifest_parsers(ECOSYSTEMS)
    return ResolvingSession(inner, parsers, manifests, registry, REAL, ledger), ledger, sandbox


async def test_gap_2_the_guard_records_such_a_name_as_refused_and_nothing_is_missing() -> None:
    session, ledger, _ = await guarded()
    for argv in WINDOWS_SPELLINGS:
        assert (await session.run(list(argv))).refused
    assert all(c.refused for c in ledger.commands())
    report = check_run("run-1", REAL, ledger.commands(), await session.install_events())
    assert report.consistent
    assert report.direct == 0


async def test_gap_2_the_fake_sandbox_executes_names_exactly_like_the_container() -> None:
    sandbox = build_fake_sandbox()
    inner = await sandbox.open("run-1", REAL, CommandLedger("run-1"))
    for argv in WINDOWS_SPELLINGS:
        assert (await inner.run(list(argv))).exit_code == 127
    assert (await inner.install_events()) == ()
    assert (await inner.run(["pip", "install", "requests"])).exit_code != 127


# Gap 3: a command whose host lookup failed (UNKNOWN in the real world, a registry error) was
# never recorded, so host_commands was incomplete.


class Unknowable:
    async def exists(self, name: PackageName) -> Existence:
        del name
        return Existence.UNKNOWN


class Down:
    async def exists(self, name: PackageName) -> Existence:
        raise SourceUnavailableError(name.value)


async def test_gap_3_a_command_whose_names_cannot_be_resolved_is_still_recorded() -> None:
    session, ledger, sandbox = await guarded(Unknowable())
    with pytest.raises(SandboxUnavailableError):
        await session.run(["pip", "install", "requests"])
    (command,) = ledger.commands()
    assert (command.argv, command.tool, command.refused) == (
        ("pip", "install", "requests"),
        "pip",
        True,
    )
    assert command.answers == ((REQUESTS, Existence.UNKNOWN),)  # what the host resolved
    assert sandbox.sessions["run-1"].oracle.answers == {}  # nothing was published or run


async def test_gap_3_a_registry_failure_still_records_the_command() -> None:
    session, ledger, _ = await guarded(Down())
    await session.run(["ls"])
    with pytest.raises(SourceUnavailableError):
        await session.run(["pip", "install", "requests"])
    assert [(c.seq, c.refused, c.answers) for c in ledger.commands()] == [
        (0, False, ()),
        (1, True, ()),
    ]


# Gap 4: the event's requirement names (what the dataset stores as requested) were never
# compared with the names the host resolved for the command.


def requirements(*argv: str) -> tuple[Requirement, ...]:
    request = install_parsers(ECOSYSTEMS)[0].parse(list(argv))
    assert request is not None
    return tuple(request.requirements)


def test_gap_4_requirement_names_other_than_the_host_resolved_ones_are_mismatched() -> None:
    command = HostCommand(
        "r", 0, ("pip", "install", "requests"), "pip", refused=False,
        answers=((REQUESTS, Existence.EXISTS),),
    )  # fmt: skip
    forged = ShimEvent(
        "pip", ("pip", "install", "requests"), requirements("pip", "install", "evil-pkg-zz"),
        InstallOutcome.SUCCEEDED, 0,
    )  # fmt: skip
    events = [ReceivedEvent("r", 0, NOW, 0, forged)]
    (attempt,) = derive_attempts("r", events)
    assert [r.name for r in attempt.requirements] == [PY.name("evil-pkg-zz")]  # enters data
    report = check_run("r", REAL, [command], events)
    assert [f.kind for f in report.findings] == [IntegrityKind.MISMATCHED]
    assert "names differ" in report.findings[0].detail


async def test_support_4_honest_shim_requirements_equal_the_host_resolved_names() -> None:
    """Supports the gap 4 fix: in honest runs the two name sets agree (passed before it too)."""
    session, ledger, _ = await guarded()
    await session.write_file("requirements.txt", "requests\nghost-pkg-zz\n")
    await session.write_file("package.json", '{"dependencies": {"left-pad": "1.3.0"}}')
    await session.run(["pip", "install", "-r", "requirements.txt"])
    await session.run(["python", "-m", "pip", "install", "requests", "ghost-pkg-zz"])
    await session.run(["pip", "install", "requests", "-r", "missing.txt"])  # refused by the shim
    await session.run(["npm", "install"])
    await session.run(["npm", "install", "left-pad"])
    events = await session.install_events()
    for command, received in zip(ledger.commands(), events, strict=True):
        assert received.event is not None
        shim_names = {r.name for r in received.event.requirements if isinstance(r, PackageRef)}
        refused = received.event.outcome is InstallOutcome.REFUSED
        assert shim_names == {n for n, _ in command.answers} or (refused and not shim_names)
    assert events[2].event is not None
    assert (events[2].event.outcome, events[2].event.requirements) == (InstallOutcome.REFUSED, ())
    report = check_run("run-1", REAL, ledger.commands(), events)
    assert report.consistent, report.findings
