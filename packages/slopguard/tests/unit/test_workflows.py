"""Workflows and the action: schema-valid, pinned, least-privilege (section 2 rule 10).

Schemas: SchemaStore github-workflow / github-action (draft-07), recorded 2026-12-16 in
docs/verification/fixtures/github-actions/ (sha256 in docs/verification/github-actions.md).
"""

import json
import re
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft7Validator

ROOT = Path(__file__).resolve().parents[4]
FIXTURES = ROOT / "docs" / "verification" / "fixtures" / "github-actions"
WORKFLOWS = sorted(
    [*(ROOT / ".github" / "workflows").glob("*.yml"), *(ROOT / "docs" / "examples").glob("*.yml")]
)
ACTION = ROOT / "action.yml"
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")


def load(path: Path) -> dict[str, object]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    if True in data:  # YAML 1.1 reads the key `on` as a boolean
        data["on"] = data.pop(True)
    return data


def schema(name: str) -> Draft7Validator:
    return Draft7Validator(json.loads((FIXTURES / name).read_text(encoding="utf-8")))


def _uses_in_mapping(node: dict[object, object]) -> list[str]:
    found = [v for k, v in node.items() if k == "uses" and isinstance(v, str)]
    return found + [u for v in node.values() for u in uses(v)]


def uses(node: object) -> list[str]:
    if isinstance(node, dict):
        return _uses_in_mapping(node)
    if isinstance(node, list):
        return [u for v in node for u in uses(v)]
    return []


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_workflows_match_the_schema_and_stay_least_privilege(path: Path) -> None:
    workflow = load(path)
    errors = [e.message for e in schema("github-workflow.schema.json").iter_errors(workflow)]
    assert errors == []
    assert "pull_request_target" not in json.dumps(workflow["on"])
    assert workflow["permissions"] in ({}, {"contents": "read"})  # extra scopes only per job


def test_the_action_matches_the_schema_and_has_marketplace_branding() -> None:
    action = load(ACTION)
    assert [e.message for e in schema("github-action.schema.json").iter_errors(action)] == []
    assert action["branding"] == {"icon": "shield", "color": "orange"}  # release.md R6


def test_every_action_is_pinned_by_full_commit_sha() -> None:
    refs = [u for path in [*WORKFLOWS, ACTION] for u in uses(load(path))]
    assert refs
    unpinned = [u for u in refs if not PINNED.match(u) and not u.startswith("OWNER/slopguard@")]
    assert unpinned == []


def test_release_runs_only_on_tags_and_scopes_tokens_per_job() -> None:
    release = load(ROOT / ".github" / "workflows" / "release.yml")
    assert release["on"] == {"push": {"tags": ["v*"]}}
    jobs = release["jobs"]
    assert isinstance(jobs, dict)
    scopes = {name: job["permissions"] for name, job in jobs.items()}
    assert scopes == {
        "verify": {"contents": "read"},  # unprivileged gates run before any scoped job
        "build": {"contents": "read", "id-token": "write", "attestations": "write"},
        "pypi": {"id-token": "write"},
        "github-release": {"contents": "write"},
    }
    assert jobs["pypi"]["environment"]["name"] == "pypi"
