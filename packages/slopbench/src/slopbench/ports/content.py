"""Ports for versioned prompts and the task bank."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from slopbench.domain.experiment import Task


@dataclass(frozen=True, slots=True)
class RenderedPrompt:
    prompt_id: str
    version: int
    text: str
    template_sha256: str  # recorded with every run


class PromptRepository(Protocol):
    def render(
        self, prompt_id: str, version: int, variables: Mapping[str, str | int | bool]
    ) -> RenderedPrompt: ...


class TaskRepository(Protocol):
    def tasks(self) -> Sequence[Task]: ...
