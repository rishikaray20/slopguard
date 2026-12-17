"""Results storage port (DuckDB adapter, ADR 0002) and the row types analysis reads back."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from slopbench.domain.experiment import RunKey
from slopbench.domain.integrity import HostCommand, IntegrityReport, ReceivedEvent
from slopbench.domain.observations import AgentRun, InstallAttempt, Mention
from slopguard.domain.names import PackageName
from slopguard.domain.verdict import HallucinationVerdict


@dataclass(frozen=True, slots=True)
class RunRecord:
    key: RunKey
    run: AgentRun
    mentions: tuple[Mention, ...]
    attempts: tuple[InstallAttempt, ...]  # derived on the host from ``events``
    commands: tuple[HostCommand, ...] = ()  # the host command record (ADR 0010)
    events: tuple[ReceivedEvent, ...] = ()  # shim events as the host collector stamped them


@dataclass(frozen=True, slots=True)
class StoredRun:
    run_id: str
    model_tag: str
    task_id: str
    mode: str
    world: str
    temperature: float
    seed: int
    rerun: int
    status: str
    steps: int


@dataclass(frozen=True, slots=True)
class StoredMention:
    run_id: str
    name: PackageName | None
    kind: str  # registry | url | vcs | path
    source: str


@dataclass(frozen=True, slots=True)
class StoredAttempt:
    run_id: str
    step: int
    outcome: str
    exit_code: int
    is_retry: bool
    names: tuple[PackageName, ...]


class ResultsStore(Protocol):
    def completed_run_ids(self) -> frozenset[str]: ...

    def save(self, record: RunRecord) -> None:
        """Store one run atomically; saving the same run id again replaces it."""
        ...

    def runs(self) -> Sequence[StoredRun]: ...

    def mentions(self) -> Sequence[StoredMention]: ...

    def attempts(self) -> Sequence[StoredAttempt]: ...

    def save_verdicts(
        self, model_tag: str, verdicts: Mapping[PackageName, HallucinationVerdict]
    ) -> None: ...

    def verdicts(self) -> Mapping[tuple[str, PackageName], HallucinationVerdict]:
        """Return verdicts keyed by (model tag, name)."""
        ...

    def host_commands(self) -> Sequence[HostCommand]: ...

    def received_events(self) -> Sequence[ReceivedEvent]: ...

    def save_integrity(self, reports: Sequence[IntegrityReport]) -> None:
        """Store the cross-check of each run, replacing an earlier one for the same run."""
        ...

    def integrity(self) -> Sequence[IntegrityReport]: ...
