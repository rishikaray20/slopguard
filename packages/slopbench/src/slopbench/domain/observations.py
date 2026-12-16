"""What a run produced: mentions, install attempts and the run record."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from slopguard.domain.errors import DomainError
from slopguard.domain.package import Requirement, Source
from slopguard.domain.text import sanitize_line


class RunStatus(StrEnum):
    COMPLETED = "completed"
    STEP_BUDGET_EXHAUSTED = "step-budget-exhausted"
    TIMED_OUT = "timed-out"
    FAILED = "failed"


class InstallOutcome(StrEnum):
    SUCCEEDED = "succeeded"  # shim reported success (nothing was downloaded)
    FAILED_NOT_FOUND = "failed-not-found"
    REFUSED = "refused"  # unparseable or disallowed request


@dataclass(frozen=True, slots=True)
class Mention:
    """A package the model referred to, with where it was found."""

    run_id: str
    requirement: Requirement
    location: str  # file path or "install-command" or "chat-response"

    def __post_init__(self) -> None:
        object.__setattr__(self, "location", sanitize_line(self.location, 200))

    @property
    def source(self) -> Source:
        return self.requirement.source


@dataclass(frozen=True, slots=True)
class InstallAttempt:
    """One install command the agent executed inside the sandbox, as seen by the shim."""

    run_id: str
    step: int
    tool: str
    requirements: tuple[Requirement, ...]
    outcome: InstallOutcome
    exit_code: int
    is_retry: bool

    def __post_init__(self) -> None:
        if self.step < 0:
            msg = "step index cannot be negative"
            raise DomainError(msg)
        object.__setattr__(self, "tool", sanitize_line(self.tool, 40))


@dataclass(frozen=True, slots=True)
class AgentRun:
    run_id: str
    status: RunStatus
    steps: int
    started_at: datetime
    finished_at: datetime
    prompt_hash: str
    error: str = ""

    def __post_init__(self) -> None:
        if self.finished_at < self.started_at or self.steps < 0:
            msg = "a run cannot finish before it starts or take negative steps"
            raise DomainError(msg)
        object.__setattr__(self, "error", sanitize_line(self.error, 500))

    @property
    def duration_seconds(self) -> float:
        return (self.finished_at - self.started_at).total_seconds()
