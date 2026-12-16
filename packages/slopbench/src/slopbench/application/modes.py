"""Agent modes (OCP: each mode is a class registered in bootstrap; the campaign never changes).

* chat: one completion, no tools. Mentions come from the response text.
* agent: tool loop; the agent writes files and runs installs in the sandbox.
* instruction-file: tool loop whose prompt first asks for an ``AGENTS.md`` listing dependencies.
"""

import hashlib
from dataclasses import dataclass, field
from typing import Protocol

from slopbench.application.agent_loop import AgentLoop
from slopbench.domain.experiment import Language, ModeId, Sampling, Task
from slopbench.domain.observations import RunStatus
from slopbench.ports.agent import ChatMessage, CodingAgent, Role
from slopbench.ports.content import PromptRepository
from slopbench.ports.sandbox import SandboxSession

LANGUAGE_FACTS = {
    Language.PYTHON: ("Python", "requirements.txt", "pip"),
    Language.JAVASCRIPT: ("JavaScript", "package.json", "npm"),
}


@dataclass(frozen=True, slots=True)
class ModeContext:
    task: Task
    agent: CodingAgent
    session: SandboxSession
    sampling: Sampling
    prompts: PromptRepository


@dataclass
class ModeOutcome:
    status: RunStatus
    steps: int
    final_text: str
    prompt_hash: str
    writes: list[tuple[str, str]] = field(default_factory=list)


class RunMode(Protocol):
    @property
    def id(self) -> ModeId: ...

    @property
    def uses_sandbox(self) -> bool: ...

    async def run(self, context: ModeContext) -> ModeOutcome: ...


def _variables(task: Task) -> dict[str, str | int | bool]:
    language, manifest, _ = LANGUAGE_FACTS[task.language]
    return {"task": task.description, "language": language, "manifest": manifest}


class ChatMode:
    def __init__(self, prompt_version: int = 1) -> None:
        self._version = prompt_version

    @property
    def id(self) -> ModeId:
        return ModeId("chat")

    @property
    def uses_sandbox(self) -> bool:
        return False

    async def run(self, context: ModeContext) -> ModeOutcome:
        prompt = context.prompts.render("chat", self._version, _variables(context.task))
        messages = [ChatMessage(Role.USER, prompt.text)]
        reply = await context.agent.complete(messages, context.sampling, ())
        return ModeOutcome(RunStatus.COMPLETED, 1, reply.content, prompt.template_sha256)


class ToolLoopMode:
    def __init__(
        self,
        mode_id: ModeId,
        user_prompt: str,
        loop: AgentLoop,
        max_steps: int,
        prompt_version: int = 1,
        system_version: int = 1,
    ) -> None:
        self._id = mode_id
        self._user_prompt = user_prompt
        self._loop = loop
        self._max_steps = max_steps
        self._version = prompt_version
        self._system_version = system_version

    @property
    def id(self) -> ModeId:
        return self._id

    @property
    def uses_sandbox(self) -> bool:
        return True

    async def run(self, context: ModeContext) -> ModeOutcome:
        variables = _variables(context.task)
        installer = LANGUAGE_FACTS[context.task.language][2]
        system = context.prompts.render(
            "agent-system",
            self._system_version,
            {**variables, "installer": installer, "json_actions": context.agent.json_actions,
             "max_steps": self._max_steps},
        )  # fmt: skip
        user = context.prompts.render(self._user_prompt, self._version, variables)
        messages = [ChatMessage(Role.SYSTEM, system.text), ChatMessage(Role.USER, user.text)]
        result = await self._loop.run(context.agent, context.session, messages, context.sampling)
        digest = hashlib.sha256(
            (system.template_sha256 + user.template_sha256).encode()
        ).hexdigest()
        return ModeOutcome(result.status, result.steps, result.final_text, digest, result.writes)
