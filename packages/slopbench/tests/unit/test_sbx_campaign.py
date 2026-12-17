"""The campaign closes every sandbox session on every path and keeps only its own events."""

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest
from sb_support import fake_config

from slopbench.adapters.fakes.sandbox import FakeSandbox
from slopbench.application.campaign import MeasurementCampaign
from slopbench.application.modes import ModeContext, ModeOutcome
from slopbench.application.sandboxing import CommandLedger
from slopbench.bootstrap.campaign import Campaign, open_campaign
from slopbench.bootstrap.shim import build_fake_sandbox
from slopbench.domain.experiment import ModeId, RegistryWorld, RunKey
from slopbench.domain.integrity import ReceivedEvent
from slopbench.domain.observations import RunStatus
from slopbench.ports.sandbox import OracleSession, SandboxSession, SandboxUnavailableError

AGENT = ModeId("agent")


class BoomError(RuntimeError):
    """A non-recoverable failure."""


@dataclass
class ScriptedMode:
    """An agent mode that fails, stalls or finishes as told (only for the first seed if set)."""

    error: BaseException | None = None
    stall: float = 0.0
    only_seed: int | None = None
    install: bool = False
    started: asyncio.Event = field(default_factory=asyncio.Event)
    id: ModeId = AGENT
    uses_sandbox: bool = True

    async def run(self, context: ModeContext) -> ModeOutcome:
        self.started.set()
        await asyncio.sleep(self.stall)
        if self.install:
            await context.session.run(["pip", "install", "requests"])
        hit = self.only_seed is None or context.sampling.seed == self.only_seed
        if self.error is not None and hit:
            raise self.error
        return ModeOutcome(RunStatus.COMPLETED, 1, "done", "h")


@dataclass
class Harness:
    runner: MeasurementCampaign
    sandbox: FakeSandbox
    campaign: Campaign

    @property
    def key(self) -> RunKey:
        return next(self.campaign.plan.run_keys())

    def closed(self) -> list[bool]:
        return [state.closed for state in self.sandbox.sessions.values()]


@asynccontextmanager
async def harness(tmp_path: Path, mode: ScriptedMode, **deps: object) -> AsyncIterator[Harness]:
    config = fake_config(tmp_path, task_limit=1, reruns=2, modes=("agent",), worlds=("real",))
    async with open_campaign(config) as campaign:
        sandbox = build_fake_sandbox()
        changed = replace(campaign.runner._deps, sandbox=sandbox, modes={AGENT: mode}, **deps)  # type: ignore[arg-type]
        yield Harness(MeasurementCampaign(changed, 5.0), sandbox, campaign)


async def test_a_non_recoverable_error_still_closes_the_session(tmp_path: Path) -> None:
    async with harness(tmp_path, ScriptedMode(BoomError("bug"))) as h:
        with pytest.raises(BoomError):
            await h.runner.execute(h.key)
        assert h.closed() == [True]
        assert h.campaign.store.runs() == []


async def test_a_failing_guard_still_closes_the_opened_session(tmp_path: Path) -> None:
    def broken_guard(
        session: OracleSession, world: RegistryWorld, ledger: CommandLedger
    ) -> SandboxSession:
        raise BoomError(world.value)

    async with harness(tmp_path, ScriptedMode(), guard_session=broken_guard) as h:
        with pytest.raises(BoomError):
            await h.runner.execute(h.key)
        assert h.closed() == [True]


async def test_cancellation_still_closes_the_session(tmp_path: Path) -> None:
    mode = ScriptedMode(stall=30)
    async with harness(tmp_path, mode) as h:
        task = asyncio.ensure_future(h.runner.execute(h.key))
        await mode.started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert h.closed() == [True]


async def test_a_recoverable_error_is_recorded_and_the_session_closed(tmp_path: Path) -> None:
    async with harness(tmp_path, ScriptedMode(SandboxUnavailableError("registry down"))) as h:
        assert await h.runner.execute(h.key) is RunStatus.FAILED
        assert h.closed() == [True]
        assert [r.status for r in h.campaign.store.runs()] == [RunStatus.FAILED]


async def test_every_run_finishes_before_a_fatal_error_is_raised(tmp_path: Path) -> None:
    async with harness(tmp_path, ScriptedMode(BoomError("bug"), only_seed=1000)) as h:
        with pytest.raises(BoomError):
            await h.runner.run(h.campaign.plan)
        keys = list(h.campaign.plan.run_keys())
        failing = [k for k in keys if k.sampling.seed == 1000]
        assert len(keys) == 2 * len(failing)  # two reruns: half the runs fail
        assert h.closed() == [True] * len(keys)
        statuses = [r.status for r in h.campaign.store.runs()]
        assert statuses == [RunStatus.COMPLETED] * (len(keys) - len(failing))


class ForgingSession:
    """Wraps a session whose events also claim another run (a broken or hostile collector)."""

    def __init__(self, inner: OracleSession) -> None:
        self._inner = inner
        self.write_file, self.read_file, self.run = inner.write_file, inner.read_file, inner.run
        self.read_manifest = inner.read_manifest

    async def install_events(self) -> Sequence[ReceivedEvent]:
        own = await self._inner.install_events()
        forged = [replace(e, run_id="someone-else", seq=e.seq + 1) for e in own]
        return [*own, *forged]

    async def stop_events(self) -> None:
        await self._inner.stop_events()

    async def close(self) -> None:
        await self._inner.close()


async def test_attempts_claiming_another_run_are_dropped(tmp_path: Path) -> None:
    def forging(
        session: OracleSession, world: RegistryWorld, ledger: CommandLedger
    ) -> SandboxSession:
        del world, ledger
        return ForgingSession(session)

    async with harness(tmp_path, ScriptedMode(install=True), guard_session=forging) as h:
        assert await h.runner.execute(h.key) is RunStatus.COMPLETED
        attempts = h.campaign.store.attempts()
        assert [(a.run_id, a.step) for a in attempts] == [(h.key.run_id, 0)]
        assert {e.run_id for e in h.campaign.store.received_events()} == {h.key.run_id}


async def test_the_host_command_record_and_events_are_stored(tmp_path: Path) -> None:
    async with harness(tmp_path, ScriptedMode(install=True)) as h:
        assert await h.runner.execute(h.key) is RunStatus.COMPLETED
        (command,) = h.campaign.store.host_commands()
        assert (command.run_id, command.seq, command.argv) == (
            h.key.run_id,
            0,
            ("pip", "install", "requests"),
        )
        (event,) = h.campaign.store.received_events()
        assert (event.run_id, event.command_seq) == (h.key.run_id, 0)
