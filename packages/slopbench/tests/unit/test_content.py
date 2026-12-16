from collections import Counter
from pathlib import Path

import pytest
from jinja2 import UndefinedError

from slopbench.adapters.prompts.templates import FilePromptRepository
from slopbench.adapters.tasks.yaml_bank import YamlTaskRepository
from slopbench.domain.experiment import Language, NicheLevel

REPO = Path(__file__).resolve().parents[4]


def test_task_bank_has_at_least_200_valid_tasks_with_provenance() -> None:
    tasks = YamlTaskRepository(REPO / "tasks" / "tasks.v1.yaml").tasks()
    assert len(tasks) >= 200
    assert len({t.task_id for t in tasks}) == len(tasks)
    languages = Counter(t.language for t in tasks)
    assert languages[Language.PYTHON] >= 100
    assert languages[Language.JAVASCRIPT] >= 100
    assert Counter(t.niche for t in tasks)[NicheLevel.NICHE] >= 80
    assert {t.provenance for t in tasks} == {"slopbench-original-v1"}


@pytest.mark.parametrize("prompt_id", ["chat", "agent", "instruction-file"])
def test_prompts_render_with_hash(prompt_id: str) -> None:
    repo = FilePromptRepository(REPO / "prompts")
    rendered = repo.render(
        prompt_id, 1, {"task": "Do X.", "language": "Python", "manifest": "requirements.txt"}
    )
    assert "Do X." in rendered.text
    assert len(rendered.template_sha256) == 64
    assert "{{" not in rendered.text


def test_agent_system_prompt_switches_protocol_text() -> None:
    repo = FilePromptRepository(REPO / "prompts")
    base: dict[str, str | int | bool] = {
        "language": "Python",
        "manifest": "requirements.txt",
        "installer": "pip",
        "max_steps": 20,
    }
    native = repo.render("agent-system", 1, {**base, "json_actions": False})
    fallback = repo.render("agent-system", 1, {**base, "json_actions": True})
    assert '"tool": "run_command"' in fallback.text
    assert '"tool"' not in native.text
    assert native.template_sha256 == fallback.template_sha256


def test_prompt_errors() -> None:
    repo = FilePromptRepository(REPO / "prompts")
    with pytest.raises(UndefinedError):
        repo.render("chat", 1, {"task": "x"})
    with pytest.raises(ValueError, match="invalid prompt"):
        repo.render("../etc", 1, {})
    with pytest.raises(FileNotFoundError):
        repo.render("chat", 99, {})


def test_sandboxed_templates_cannot_reach_python_internals(tmp_path: Path) -> None:
    (tmp_path / "evil").mkdir()
    (tmp_path / "evil" / "v1.md.j2").write_text("{{ ''.__class__.__mro__ }}", encoding="utf-8")
    with pytest.raises(Exception, match=r"unsafe|not safely"):
        FilePromptRepository(tmp_path).render("evil", 1, {})
