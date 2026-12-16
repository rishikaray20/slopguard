"""Task bank loaded from YAML (``yaml.safe_load`` only), validated with pydantic at the edge."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from slopbench.domain.experiment import Language, NicheLevel, Task
from slopguard.domain.names import NPM, PYPI

_PREFIX = {Language.PYTHON: "py", Language.JAVASCRIPT: "js"}
_ECOSYSTEM = {Language.PYTHON: PYPI, Language.JAVASCRIPT: NPM}

type Entry = tuple[NicheLevel, str]


class _Bank(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[1]
    provenance: str
    python: dict[str, list[Entry]]
    javascript: dict[str, list[Entry]]


class YamlTaskRepository:
    def __init__(self, path: Path) -> None:
        self._path = path

    def tasks(self) -> list[Task]:
        bank = _Bank.model_validate(yaml.safe_load(self._path.read_text(encoding="utf-8")))
        sections = {Language.PYTHON: bank.python, Language.JAVASCRIPT: bank.javascript}
        return [
            Task(
                task_id=f"{_PREFIX[language]}-{domain}-{index:02d}",
                language=language,
                domain=domain,
                niche=niche,
                description=description,
                ecosystem=_ECOSYSTEM[language],
                provenance=bank.provenance,
            )
            for language, domains in sections.items()
            for domain, entries in domains.items()
            for index, (niche, description) in enumerate(entries, 1)
        ]
