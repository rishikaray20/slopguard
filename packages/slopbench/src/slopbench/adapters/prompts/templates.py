"""Prompt templates on disk: ``prompts/<id>/v<N>.md.j2``, loaded by id and version.

Rendering uses Jinja2's sandboxed environment with StrictUndefined, so a missing variable is
an error rather than silently empty text. The template's sha256 is returned with every render
and stored with each run.
"""

import hashlib
import re
from collections.abc import Mapping
from pathlib import Path

from jinja2 import StrictUndefined
from jinja2.sandbox import SandboxedEnvironment

from slopbench.ports.content import RenderedPrompt

_PROMPT_ID = re.compile(r"^[a-z][a-z0-9-]{0,40}$")


class FilePromptRepository:
    def __init__(self, root: Path) -> None:
        self._root = root
        # Prompts are Markdown sent to a model, not HTML, so HTML autoescaping would corrupt them.
        self._env = SandboxedEnvironment(
            undefined=StrictUndefined, autoescape=False, keep_trailing_newline=True
        )

    def render(
        self, prompt_id: str, version: int, variables: Mapping[str, str | int | bool]
    ) -> RenderedPrompt:
        if not _PROMPT_ID.fullmatch(prompt_id) or version < 1:
            msg = f"invalid prompt reference {prompt_id!r} v{version}"
            raise ValueError(msg)
        source = (self._root / prompt_id / f"v{version}.md.j2").read_bytes()
        text = self._env.from_string(source.decode("utf-8")).render(**variables)
        return RenderedPrompt(
            prompt_id, version, text.strip() + "\n", hashlib.sha256(source).hexdigest()
        )
