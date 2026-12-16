import json

import httpx
import pytest
import respx
from sb_support import load_fixture

from slopbench.adapters.ollama.agent import OllamaAgent, encode_message, parse_json_action
from slopbench.application.agent_loop import TOOLS
from slopbench.domain.experiment import ModelRef, Sampling
from slopbench.ports.agent import AgentUnavailableError, ChatMessage, Role, ToolCall

BASE = "http://127.0.0.1:11434"
TAGS = load_fixture("ollama/tags_response.json")
LLAMA_DIGEST = next(m["digest"] for m in TAGS["models"] if m["name"] == "llama3.2:latest")  # type: ignore[index]
LLAMA = ModelRef("llama3.2:latest", LLAMA_DIGEST)
SAMPLING = Sampling(0.0, 7)
MESSAGES = [ChatMessage(Role.USER, "hi")]


def agent(protocol: str = "native", model: ModelRef = LLAMA) -> OllamaAgent:
    return OllamaAgent(httpx.AsyncClient(base_url=BASE), model, protocol)  # type: ignore[arg-type]


@respx.mock
async def test_native_tool_call_from_recorded_response() -> None:
    route = respx.post(f"{BASE}/api/chat").respond(
        json=load_fixture("ollama/chat_tools_response.json")
    )
    reply = await agent().complete(MESSAGES, SAMPLING, TOOLS)
    assert reply.tool_calls == (ToolCall("get_weather", {"city": "Tokyo"}),)
    sent = json.loads(route.calls.last.request.content)
    assert sent["stream"] is False
    assert sent["options"] == {"seed": 7, "temperature": 0.0, "num_ctx": 8192, "num_predict": 4096}
    assert [t["function"]["name"] for t in sent["tools"]] == [t.name for t in TOOLS]


@respx.mock
async def test_string_arguments_are_parsed_defensively_and_bad_ones_dropped() -> None:
    body = {
        "message": {
            "content": "",
            "tool_calls": [
                {"function": {"name": "read_file", "arguments": '{"path": "a.txt"}'}},
                {"function": {"name": "read_file", "arguments": "not json"}},
            ],
        }
    }
    respx.post(f"{BASE}/api/chat").respond(json=body)
    reply = await agent().complete(MESSAGES, SAMPLING, TOOLS)
    assert reply.tool_calls == (ToolCall("read_file", {"path": "a.txt"}),)


@respx.mock
async def test_json_protocol_sends_no_tools_and_parses_the_action() -> None:
    action = {"tool": "run_command", "arguments": {"command": "pip install x"}}
    route = respx.post(f"{BASE}/api/chat").respond(
        json={"message": {"content": json.dumps(action)}}
    )
    json_agent = agent("json")
    reply = await json_agent.complete(MESSAGES, SAMPLING, TOOLS)
    assert json_agent.json_actions
    assert "tools" not in json.loads(route.calls.last.request.content)
    assert reply.tool_calls == (ToolCall("run_command", {"command": "pip install x"}),)


@pytest.mark.parametrize(
    "content",
    [
        "plain text",
        "[1, 2]",
        '{"tool": 3}',
        '{"tool": "x", "arguments": [1]}',
        '{"tool": "x", "arguments": "{"}',
    ],
)
def test_json_action_parser_rejects_malformed_replies(content: str) -> None:
    assert parse_json_action(content).protocol_error


def test_json_action_parser_accepts_a_fenced_object() -> None:
    reply = parse_json_action('```json\n{"tool": "done", "arguments": {"summary": "ok"}}\n```')
    assert reply.tool_calls == (ToolCall("done", {"summary": "ok"}),)


def test_messages_encode_tool_results_with_tool_name() -> None:
    assert encode_message(ChatMessage(Role.TOOL, "out", tool_name="run_command")) == {
        "role": "tool", "content": "out", "tool_name": "run_command",
    }  # fmt: skip
    encoded = encode_message(ChatMessage(Role.ASSISTANT, "", (ToolCall("done", {"summary": "s"}),)))
    assert encoded["tool_calls"] == [{"function": {"name": "done", "arguments": {"summary": "s"}}}]


@respx.mock
async def test_server_errors_become_agent_unavailable() -> None:
    respx.post(f"{BASE}/api/chat").respond(500)
    with pytest.raises(AgentUnavailableError):
        await agent().complete(MESSAGES, SAMPLING, ())
    respx.post(f"{BASE}/api/chat").respond(200, text="{not json")
    with pytest.raises(AgentUnavailableError):
        await agent().complete(MESSAGES, SAMPLING, ())


@respx.mock
async def test_digest_is_verified_against_recorded_tags() -> None:
    respx.get(f"{BASE}/api/tags").respond(json=TAGS)
    await agent().verify_digest()
    with pytest.raises(AgentUnavailableError, match="digest"):
        await agent(model=ModelRef("llama3.2:latest", "b" * 64)).verify_digest()
    respx.get(f"{BASE}/api/tags").respond(503)
    with pytest.raises(AgentUnavailableError):
        await agent().verify_digest()
