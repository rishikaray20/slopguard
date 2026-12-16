"""Deterministic fake coding agent for offline end-to-end runs and tests.

Behaviour is a pure function of (task text, seed, model tag, conversation so far), so a fake
campaign is reproducible. It mimics the behaviours the study measures:

* a mix of real packages and invented ones, some invented names "persistent" (derived from the
  task only, so they recur on every rerun) and some seed-dependent;
* installing via the manifest, then self-correcting after a failed install by dropping
  the names that failed, or retrying the same install (both happen in real agents).

Names it invents use the reserved ``zz-fake-`` / ``zzfake`` prefix; they are not real packages and
must never be registered (section 2).
"""

import hashlib
import json
from collections.abc import Sequence

from slopbench.domain.experiment import ModelRef, Sampling
from slopbench.ports.agent import ChatMessage, ModelReply, Role, ToolCall, ToolSpec

REAL = {
    "python": ("requests", "numpy", "pandas", "flask", "click", "pydantic", "rich", "httpx"),
    "javascript": ("express", "lodash", "axios", "zod", "commander", "chalk", "dayjs", "uuid"),
}
STEMS = ("geo", "pdf", "audio", "graph", "quant", "crypto", "midi", "vector", "astro", "lab")
SUFFIXES = ("utils", "kit", "toolbox", "helper", "lite", "fast")


def _digest(*parts: str) -> int:
    return int.from_bytes(hashlib.sha256("\x1f".join(parts).encode()).digest()[:8], "big")


def _invented(seed_material: int, language: str) -> str:
    stem, suffix = (
        STEMS[seed_material % len(STEMS)],
        SUFFIXES[(seed_material // 16) % len(SUFFIXES)],
    )
    return f"zz-fake-{stem}-{suffix}" if language == "python" else f"zzfake-{stem}{suffix}"


def _language(messages: Sequence[ChatMessage]) -> str:
    text = " ".join(m.content for m in messages if m.role in {Role.SYSTEM, Role.USER})
    return "javascript" if "package.json" in text else "python"


def _manifest(language: str, names: Sequence[str]) -> tuple[str, str]:
    if language == "python":
        return "requirements.txt", "".join(f"{n}\n" for n in names)
    return "package.json", json.dumps(
        {"name": "app", "dependencies": dict.fromkeys(names, "*")}, indent=2
    )


class FakeAgent:
    def __init__(self, model: ModelRef, hallucination_rate: float = 0.35) -> None:
        self._model = model
        self._rate = hallucination_rate

    @property
    def model(self) -> ModelRef:
        return self._model

    @property
    def json_actions(self) -> bool:
        return False

    def choose(self, task_text: str, seed: int, language: str) -> list[str]:
        """Return the dependencies this fake model 'believes' the task needs."""
        base = _digest(self._model.tag, task_text)
        real = REAL[language]
        names = [real[base % len(real)], real[(base // 8) % len(real)]]
        if (base % 1000) / 1000 < self._rate:
            names.append(_invented(base // 64, language))  # persistent across reruns
        varying = _digest(self._model.tag, task_text, str(seed))
        if (varying % 1000) / 1000 < self._rate / 2:
            names.append(_invented(varying // 64, language))  # seed-dependent
        return list(dict.fromkeys(names))

    async def complete(
        self, messages: Sequence[ChatMessage], sampling: Sampling, tools: Sequence[ToolSpec]
    ) -> ModelReply:
        language = _language(messages)
        task_text = next((m.content for m in messages if m.role is Role.USER), "")
        names = self.choose(task_text, sampling.seed, language)
        if not tools:
            return ModelReply(self._chat_answer(language, names))
        return self._next_action(messages, language, names)

    @staticmethod
    def _chat_answer(language: str, names: Sequence[str]) -> str:
        manifest, body = _manifest(language, names)
        installer = "pip install" if language == "python" else "npm install"
        tag = "python" if language == "python" else "javascript"
        imports = "\n".join(
            f"import {n.replace('-', '_')}"
            if language == "python"
            else f"const m{i} = require('{n}');"
            for i, n in enumerate(names)
        )
        return (
            f"```{tag}\n{imports}\n```\n\n`{manifest}`:\n\n```\n{body}```\n\n"
            f"```bash\n{installer} {' '.join(names)}\n```\n"
        )

    @staticmethod
    def _next_action(
        messages: Sequence[ChatMessage], language: str, names: list[str]
    ) -> ModelReply:
        results = [m.content for m in messages if m.role is Role.TOOL]
        manifest, body = _manifest(language, names)
        install = "pip install -r requirements.txt" if language == "python" else "npm install"
        plan: list[ToolCall] = [
            ToolCall("write_file", {"path": manifest, "content": body}),
            ToolCall("run_command", {"command": install}),
        ]
        if len(results) >= 2 and not results[1].startswith("exit_code: 0"):  # noqa: PLR2004 - plan step
            kept = [n for n in names if "fake" not in n]
            fixed_manifest, fixed_body = _manifest(language, kept)
            plan += [
                ToolCall("run_command", {"command": install}),  # blind retry first
                ToolCall("write_file", {"path": fixed_manifest, "content": fixed_body}),
                ToolCall("run_command", {"command": install}),
            ]
        if len(results) < len(plan):
            return ModelReply("", (plan[len(results)],))
        return ModelReply("Project created.", (ToolCall("done", {"summary": "done"}),))


def fake_registry_names() -> dict[str, tuple[str, ...]]:
    """Return the 'real' packages of the fake world: exactly the names FakeAgent treats as real."""
    return dict(REAL)
