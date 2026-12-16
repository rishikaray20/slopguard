"""Ollama replies are bounded: generation cap, byte cap, and truncation before the history."""

import json
from collections.abc import AsyncIterator

import httpx
import pytest
import respx

from slopbench.adapters.ollama import agent as ollama
from slopbench.adapters.ollama.agent import OllamaAgent
from slopbench.application.agent_loop import TOOLS
from slopbench.domain.experiment import ModelRef, Sampling
from slopbench.ports.agent import AgentUnavailableError, ChatMessage, Role

BASE = "http://127.0.0.1:11434"
MODEL = ModelRef("m:1", "a" * 64)
MESSAGES = [ChatMessage(Role.USER, "hi")]
SAMPLING = Sampling(0.0, 7)


def make(protocol: str = "native", **kwargs: int) -> OllamaAgent:
    return OllamaAgent(httpx.AsyncClient(base_url=BASE), MODEL, protocol, **kwargs)  # type: ignore[arg-type]


@respx.mock
async def test_generation_is_capped_with_num_predict() -> None:
    route = respx.post(f"{BASE}/api/chat").respond(json={"message": {"content": "ok"}})
    await make().complete(MESSAGES, SAMPLING, ())
    assert json.loads(route.calls.last.request.content)["options"]["num_predict"] == 4096
    await make(num_predict=256).complete(MESSAGES, SAMPLING, ())
    assert json.loads(route.calls.last.request.content)["options"]["num_predict"] == 256


@respx.mock
async def test_an_oversized_reply_is_refused() -> None:
    padding = "x" * (ollama.MAX_REPLY_BYTES + 1)
    respx.post(f"{BASE}/api/chat").respond(json={"message": {"content": padding}})
    with pytest.raises(AgentUnavailableError, match="ReplyTooLargeError"):
        await make().complete(MESSAGES, SAMPLING, ())


async def test_a_declared_oversized_reply_is_refused_before_reading() -> None:
    declared = {"content-length": str(ollama.MAX_REPLY_BYTES + 1)}
    response = httpx.Response(200, headers=declared, content=b"{}")
    with pytest.raises(ollama.ReplyTooLargeError, match="declares"):
        await ollama.read_capped(response, ollama.MAX_REPLY_BYTES)


@respx.mock
async def test_content_is_truncated_before_it_enters_the_history() -> None:
    long_text = "y" * (ollama.MAX_CONTENT_CHARS + 500)
    respx.post(f"{BASE}/api/chat").respond(json={"message": {"content": long_text}})
    reply = await make().complete(MESSAGES, SAMPLING, ())
    assert len(reply.content) == ollama.MAX_CONTENT_CHARS


@respx.mock
async def test_tool_calls_and_their_arguments_are_truncated() -> None:
    arguments = {f"k{i}": "v" for i in range(ollama.MAX_ARGUMENTS + 5)}
    call = {"function": {"name": "read_file", "arguments": arguments}}
    body = {"message": {"content": "", "tool_calls": [call] * (ollama.MAX_TOOL_CALLS + 5)}}
    respx.post(f"{BASE}/api/chat").respond(json=body)
    reply = await make().complete(MESSAGES, SAMPLING, TOOLS)
    assert len(reply.tool_calls) == ollama.MAX_TOOL_CALLS
    assert {len(c.arguments) for c in reply.tool_calls} == {ollama.MAX_ARGUMENTS}


async def test_an_undeclared_oversized_stream_is_cut_off() -> None:
    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(5):
            yield b"z" * (1024 * 1024)

    response = httpx.Response(200, content=chunks())
    assert "content-length" not in response.headers
    with pytest.raises(ollama.ReplyTooLargeError, match="exceeded"):
        await ollama.read_capped(response, ollama.MAX_REPLY_BYTES)
