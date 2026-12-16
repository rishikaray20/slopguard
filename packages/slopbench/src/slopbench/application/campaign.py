"""MeasurementCampaign: resumable, idempotent execution of a run plan (section 5).

Each run is identified by its RunKey hash. Completed ids are skipped, every finished run is
written atomically (a checkpoint), and concurrency is bounded so local hardware is not
overloaded.
"""

import asyncio
import itertools
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from slopbench.application.mentions import MentionExtractor
from slopbench.application.modes import ModeContext, ModeOutcome, RunMode
from slopbench.domain.experiment import ModeId, ModelRef, RegistryWorld, RunKey, Sampling, Task
from slopbench.domain.observations import AgentRun, InstallAttempt, RunStatus
from slopbench.ports.agent import AgentUnavailableError, CodingAgent
from slopbench.ports.content import PromptRepository
from slopbench.ports.results import ResultsStore, RunRecord
from slopbench.ports.sandbox import (
    CommandResult,
    OracleSession,
    Sandbox,
    SandboxSession,
    SandboxUnavailableError,
)
from slopguard.ports.registry import SourceUnavailableError
from slopguard.ports.storage import Clock

RECOVERABLE = (AgentUnavailableError, SandboxUnavailableError, SourceUnavailableError)


def sample_tasks(tasks: Sequence[Task], limit: int | None) -> list[Task]:
    """Pick ``limit`` tasks round-robin across (language, domain): small samples stay balanced."""
    if limit is None or limit >= len(tasks):
        return list(tasks)
    groups: dict[tuple[str, str], list[Task]] = {}
    for task in sorted(tasks, key=lambda t: t.task_id):
        groups.setdefault((task.language.value, task.domain), []).append(task)
    ordered = [g for _, g in sorted(groups.items())]
    rounds = itertools.zip_longest(*ordered)
    interleaved = [task for round_ in rounds for task in round_ if task is not None]
    return interleaved[:limit]


@dataclass(frozen=True, slots=True)
class CampaignPlan:
    models: Sequence[ModelRef]
    tasks: Sequence[Task]
    modes: Sequence[ModeId]
    worlds: Sequence[RegistryWorld]
    temperatures: Sequence[float]
    reruns: int
    base_seed: int
    worldless_modes: frozenset[ModeId] = frozenset({ModeId("chat")})

    def run_keys(self) -> Iterator[RunKey]:
        grid = itertools.product(
            self.models, self.tasks, self.modes, self.worlds, self.temperatures
        )
        for model, task, mode, world, temperature in grid:
            if mode in self.worldless_modes and world is not self.worlds[0]:
                continue  # the registry world cannot affect a run without tools
            for rerun in range(self.reruns):
                sampling = Sampling(temperature, self.base_seed + rerun)
                yield RunKey(model, task.task_id, mode, world, sampling, rerun)


@dataclass(frozen=True, slots=True)
class _Timing:
    started: datetime
    error: str


@dataclass(frozen=True, slots=True)
class CampaignSummary:
    planned: int
    skipped: int
    executed: int
    failed: int


class DetachedSession:
    """Session for modes that use no sandbox; any use is refused."""

    async def write_file(self, path: str, content: str) -> CommandResult:
        del path, content
        return CommandResult.refusal("no sandbox in this mode")

    async def read_file(self, path: str) -> CommandResult:
        del path
        return CommandResult.refusal("no sandbox in this mode")

    async def run(self, argv: Sequence[str]) -> CommandResult:
        del argv
        return CommandResult.refusal("no sandbox in this mode")

    async def install_attempts(self) -> Sequence[InstallAttempt]:
        return ()

    async def close(self) -> None:
        return None


@dataclass(frozen=True, slots=True)
class CampaignDeps:
    agents: Mapping[str, CodingAgent]
    modes: Mapping[ModeId, RunMode]
    tasks: Mapping[str, Task]
    sandbox: Sandbox
    guard_session: Callable[[OracleSession], SandboxSession]
    prompts: PromptRepository
    extractor: MentionExtractor
    store: ResultsStore
    clock: Clock


class MeasurementCampaign:
    def __init__(
        self, deps: CampaignDeps, run_timeout_seconds: float, concurrency: int = 1
    ) -> None:
        self._deps = deps
        self._timeout = run_timeout_seconds
        self._gate = asyncio.Semaphore(concurrency)

    async def run(self, plan: CampaignPlan, limit: int | None = None) -> CampaignSummary:
        keys = list(plan.run_keys())
        done = self._deps.store.completed_run_ids()
        todo = [k for k in keys if k.run_id not in done][:limit]
        results = await asyncio.gather(*(self._guarded(k) for k in todo))
        failed = sum(1 for status in results if status is RunStatus.FAILED)
        return CampaignSummary(len(keys), len(keys) - len(todo), len(todo), failed)

    async def _guarded(self, key: RunKey) -> RunStatus:
        async with self._gate:
            return await self.execute(key)

    async def execute(self, key: RunKey) -> RunStatus:
        deps = self._deps
        mode, task = deps.modes[key.mode], deps.tasks[key.task_id]
        started = deps.clock.now()
        session: SandboxSession = DetachedSession()
        outcome = ModeOutcome(RunStatus.FAILED, 0, "", "")
        error = ""
        try:
            if mode.uses_sandbox:
                session = deps.guard_session(await deps.sandbox.open(key.run_id, key.world))
            context = ModeContext(
                task, deps.agents[key.model.tag], session, key.sampling, deps.prompts
            )
            outcome = await asyncio.wait_for(mode.run(context), self._timeout)
        except TimeoutError:
            outcome.status, error = RunStatus.TIMED_OUT, "wall-clock timeout"
        except RECOVERABLE as exc:
            error = f"{type(exc).__name__}: {exc}"
        try:
            attempts = tuple(await session.install_attempts())
        finally:  # never leak a container, whatever the log looks like
            await session.close()
        self._save(key, task, outcome, attempts, _Timing(started, error))
        return outcome.status

    def _save(
        self,
        key: RunKey,
        task: Task,
        outcome: ModeOutcome,
        attempts: tuple[InstallAttempt, ...],
        timing: "_Timing",
    ) -> None:
        run = AgentRun(
            key.run_id, outcome.status, outcome.steps, timing.started, self._deps.clock.now(),
            outcome.prompt_hash, timing.error,
        )  # fmt: skip
        mentions = self._deps.extractor.extract(
            key.run_id, task.language, outcome.writes, outcome.final_text, attempts
        )
        self._deps.store.save(RunRecord(key, run, tuple(mentions), attempts))
