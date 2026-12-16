"""The coding-agent port (ADR 0005).

Native tool calling and the JSON-action fallback both sit behind this one interface; the
agent loop cannot tell them apart.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from slopbench.domain.experiment import ModelRef, Sampling


class AgentUnavailableError(RuntimeError):
    """The model backend could not answer."""


class Role(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


@dataclass(frozen=True, slots=True)
class ToolCall:
    name: str
    arguments: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: Role
    content: str
    tool_calls: tuple[ToolCall, ...] = field(default=())
    tool_name: str | None = None


@dataclass(frozen=True, slots=True)
class ToolParameter:
    name: str
    description: str


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: tuple[ToolParameter, ...]


@dataclass(frozen=True, slots=True)
class ModelReply:
    content: str
    tool_calls: tuple[ToolCall, ...] = field(default=())
    protocol_error: str = ""  # the reply could not be understood (e.g. invalid JSON action)


class CodingAgent(Protocol):
    @property
    def model(self) -> ModelRef: ...

    @property
    def json_actions(self) -> bool:
        """Return True when the model needs the JSON-action protocol in its prompt."""
        ...

    async def complete(
        self, messages: Sequence[ChatMessage], sampling: Sampling, tools: Sequence[ToolSpec]
    ) -> ModelReply:
        """Return the next reply. With ``tools`` empty, a plain chat completion."""
        ...
