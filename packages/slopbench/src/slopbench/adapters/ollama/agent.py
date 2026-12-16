"""Ollama CodingAgent (docs/verification/ollama.md, ADR 0005).

* ``POST /api/chat`` with ``stream: false`` and ``options.seed``/``temperature``/``num_ctx``,
  plus ``options.num_predict`` so generation is bounded.
* The reply body is read in chunks and refused past ``MAX_REPLY_BYTES``. Message content, the
  number of tool calls and the arguments per call are truncated before they reach the history.
* Native tool calling: ``tools`` in the request; ``message.tool_calls[].function.arguments``
  is documented as an object (a string is tolerated and parsed defensively).
* JSON-action fallback for models without the tools capability: no ``tools`` in the request;
  the reply must be exactly one JSON object ``{"tool": ..., "arguments": {...}}``.
* The endpoint is validated as loopback-only by the campaign config.
"""

import itertools
import json
from collections.abc import Mapping, Sequence
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from slopbench.domain.experiment import ModelRef, Sampling
from slopbench.ports.agent import (
    AgentUnavailableError,
    ChatMessage,
    ModelReply,
    Role,
    ToolCall,
    ToolSpec,
)

MAX_ARGUMENT_CHARS = 200_000
MAX_ARGUMENTS = 16  # keys kept per tool call
MAX_TOOL_CALLS = 16  # tool calls kept per reply
MAX_CONTENT_CHARS = 100_000  # assistant text kept per reply
MAX_REPLY_BYTES = 4 * 1024 * 1024  # like the fetcher's capped read
DEFAULT_NUM_PREDICT = 4096
type Protocol = Literal["native", "json"]


class ReplyTooLargeError(ValueError):
    """The model server sent more than MAX_REPLY_BYTES."""


async def read_capped(response: httpx.Response, limit: int) -> bytes:
    """Read the body in chunks, refusing it as soon as it exceeds ``limit`` bytes."""
    declared = response.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        msg = f"reply declares {declared} bytes (cap {limit})"
        raise ReplyTooLargeError(msg)
    chunks: list[bytes] = []
    total = 0
    async for chunk in response.aiter_bytes():
        total += len(chunk)
        if total > limit:
            msg = f"reply exceeded {limit} bytes"
            raise ReplyTooLargeError(msg)
        chunks.append(chunk)
    return b"".join(chunks)


class _Edge(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class _Function(_Edge):
    name: str
    arguments: dict[str, object] | str = Field(default_factory=dict)


class _Call(_Edge):
    function: _Function


class _Message(_Edge):
    content: str = ""
    tool_calls: list[_Call] = Field(default_factory=list)


class _ChatReply(_Edge):
    message: _Message


class _Tag(_Edge):
    name: str
    digest: str


class _Tags(_Edge):
    models: list[_Tag]


def _arguments(raw: Mapping[str, object] | str) -> dict[str, str] | None:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return None
    if not isinstance(raw, Mapping):
        return None
    kept = itertools.islice(raw.items(), MAX_ARGUMENTS)
    return {str(k)[:MAX_ARGUMENT_CHARS]: str(v)[:MAX_ARGUMENT_CHARS] for k, v in kept}


def parse_json_action(content: str) -> ModelReply:
    """Strict JSON-action fallback: exactly one object with ``tool`` and ``arguments``."""
    text = content.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return ModelReply(content, protocol_error="reply was not a single JSON object")
    tool = data.get("tool") if isinstance(data, dict) else None
    arguments = _arguments(data.get("arguments", {})) if isinstance(data, dict) else None
    if not isinstance(tool, str) or arguments is None:
        return ModelReply(content, protocol_error='expected {"tool": name, "arguments": {...}}')
    return ModelReply(content, (ToolCall(tool[:40], arguments),))


def tool_schema(spec: ToolSpec) -> dict[str, object]:
    properties = {p.name: {"type": "string", "description": p.description} for p in spec.parameters}
    return {
        "type": "function",
        "function": {
            "name": spec.name,
            "description": spec.description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(properties),
            },
        },
    }


def encode_message(message: ChatMessage) -> dict[str, object]:
    encoded: dict[str, object] = {"role": message.role.value, "content": message.content}
    if message.tool_calls:
        encoded["tool_calls"] = [
            {"function": {"name": c.name, "arguments": dict(c.arguments)}}
            for c in message.tool_calls
        ]
    if message.role is Role.TOOL and message.tool_name:
        encoded["tool_name"] = message.tool_name
    return encoded


def _valid_calls(message: _Message) -> tuple[ToolCall, ...]:
    """Native tool calls whose arguments decode to an object; malformed ones are dropped."""
    kept = message.tool_calls[:MAX_TOOL_CALLS]
    calls = [(c.function.name, _arguments(c.function.arguments)) for c in kept]
    return tuple(ToolCall(name[:40], args) for name, args in calls if args is not None)


class OllamaAgent:
    def __init__(
        self,
        client: httpx.AsyncClient,
        model: ModelRef,
        protocol: Protocol,
        num_ctx: int = 8192,
        *,
        num_predict: int = DEFAULT_NUM_PREDICT,
    ) -> None:
        self._client = client
        self._model = model
        self._protocol = protocol
        self._num_ctx = num_ctx
        self._num_predict = num_predict

    @property
    def model(self) -> ModelRef:
        return self._model

    @property
    def json_actions(self) -> bool:
        return self._protocol == "json"

    async def complete(
        self, messages: Sequence[ChatMessage], sampling: Sampling, tools: Sequence[ToolSpec]
    ) -> ModelReply:
        reply = await self._post(self._payload(messages, sampling, tools))
        content = reply.message.content[:MAX_CONTENT_CHARS]
        if tools and self._protocol == "json":
            return parse_json_action(content)
        return ModelReply(content, _valid_calls(reply.message))

    def _payload(
        self, messages: Sequence[ChatMessage], sampling: Sampling, tools: Sequence[ToolSpec]
    ) -> dict[str, object]:
        payload: dict[str, object] = {
            "model": self._model.tag,
            "messages": [encode_message(m) for m in messages],
            "stream": False,
            "options": {
                "seed": sampling.seed,
                "temperature": sampling.temperature,
                "num_ctx": self._num_ctx,
                "num_predict": self._num_predict,
            },
        }
        if tools and self._protocol == "native":
            payload["tools"] = [tool_schema(t) for t in tools]
        return payload

    async def _post(self, payload: Mapping[str, object]) -> _ChatReply:
        try:
            async with self._client.stream("POST", "/api/chat", json=payload) as response:
                response.raise_for_status()
                body = await read_capped(response, MAX_REPLY_BYTES)
            return _ChatReply.model_validate_json(body)
        except (httpx.HTTPError, ValidationError, ValueError) as exc:
            msg = f"Ollama chat failed: {type(exc).__name__}"
            raise AgentUnavailableError(msg) from exc

    async def verify_digest(self) -> None:
        """Fail unless the locally installed tag has the configured manifest digest."""
        try:
            response = await self._client.get("/api/tags")
            response.raise_for_status()
            tags = _Tags.model_validate(response.json())
        except (httpx.HTTPError, ValidationError, ValueError) as exc:
            msg = f"Ollama tags failed: {type(exc).__name__}"
            raise AgentUnavailableError(msg) from exc
        wanted = self._model.digest.removeprefix("sha256:")
        if not any(t.name == self._model.tag and t.digest == wanted for t in tags.models):
            msg = f"{self._model.tag} is not installed with digest {wanted[:12]}"
            raise AgentUnavailableError(msg)
