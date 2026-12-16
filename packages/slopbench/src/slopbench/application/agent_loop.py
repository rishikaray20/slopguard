"""Tool loop shared by the agent and instruction-file modes.

Model output is untrusted: tool arguments are length-checked, commands go through the
allow-list (``check_command``) and every effect happens inside the sandbox session.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from slopbench.application.command_policy import check_command, check_path
from slopbench.domain.experiment import Sampling
from slopbench.domain.observations import RunStatus
from slopbench.ports.agent import (
    ChatMessage,
    CodingAgent,
    Role,
    ToolCall,
    ToolParameter,
    ToolSpec,
)
from slopbench.ports.sandbox import CommandResult, SandboxSession

MAX_FILE_CHARS = 200_000
RESULT_CHARS = 4_000
DONE = "done"

TOOLS = (
    ToolSpec(
        "write_file",
        "Create or overwrite a file in the project directory.",
        (ToolParameter("path", "relative path"), ToolParameter("content", "full file text")),
    ),
    ToolSpec(
        "read_file",
        "Read a file from the project directory.",
        (ToolParameter("path", "relative path"),),
    ),
    ToolSpec(
        "run_command",
        "Run one program with arguments (no shell). Installers: pip, uv, npm, npx, yarn, pnpm.",
        (ToolParameter("command", "for example: pip install requests"),),
    ),
    ToolSpec("done", "Finish the task.", (ToolParameter("summary", "what was built"),)),
)


@dataclass
class LoopResult:
    status: RunStatus
    steps: int
    final_text: str = ""
    writes: list[tuple[str, str]] = field(default_factory=list)  # every version written


def _format(result: CommandResult) -> str:
    text = f"exit_code: {result.exit_code}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    return text[:RESULT_CHARS]


class AgentLoop:
    def __init__(self, step_budget: int) -> None:
        self._budget = step_budget

    async def run(
        self,
        agent: CodingAgent,
        session: SandboxSession,
        messages: list[ChatMessage],
        sampling: Sampling,
    ) -> LoopResult:
        result = LoopResult(RunStatus.STEP_BUDGET_EXHAUSTED, 0)
        while result.steps < self._budget:
            reply = await agent.complete(messages, sampling, TOOLS)
            messages.append(ChatMessage(Role.ASSISTANT, reply.content, reply.tool_calls))
            if reply.protocol_error:
                messages.append(ChatMessage(Role.USER, f"Invalid action: {reply.protocol_error}"))
                result.steps += 1
                continue
            if not reply.tool_calls or any(c.name == DONE for c in reply.tool_calls):
                result.status, result.final_text = RunStatus.COMPLETED, reply.content
                return result
            for call in reply.tool_calls[: self._budget - result.steps]:
                result.steps += 1
                outcome = await self._dispatch(call, session, result.writes)
                messages.append(ChatMessage(Role.TOOL, _format(outcome), tool_name=call.name))
        return result

    async def _dispatch(
        self, call: ToolCall, session: SandboxSession, writes: list[tuple[str, str]]
    ) -> CommandResult:
        args: Mapping[str, str] = call.arguments
        if call.name == "write_file":
            return await self._write(session, args, writes)
        if call.name == "read_file":
            return await session.read_file(args.get("path", ""))
        if call.name == "run_command":
            verdict = check_command(args.get("command", ""))
            return (
                await session.run(verdict.argv)
                if verdict.allowed
                else CommandResult.refusal(verdict.reason)
            )
        return CommandResult.refusal(f"unknown tool {call.name[:40]!r}")

    @staticmethod
    async def _write(
        session: SandboxSession, args: Mapping[str, str], writes: list[tuple[str, str]]
    ) -> CommandResult:
        path, content = check_path(args.get("path", "")), args.get("content", "")
        if path is None:
            return CommandResult.refusal("path must stay inside the project directory")
        if len(content) > MAX_FILE_CHARS:
            return CommandResult.refusal("file too large")
        outcome = await session.write_file(path, content)
        if outcome.exit_code == 0:
            writes.append((path, content))
        return outcome
