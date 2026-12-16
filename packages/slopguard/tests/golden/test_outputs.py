"""Golden tests for the text, JSON and SARIF reports. Regenerate with SLOPGUARD_UPDATE_GOLDEN=1."""

import json
import os
from collections.abc import Callable
from pathlib import Path

import pytest
from check_world import REQUIREMENTS, run_check
from jsonschema import Draft7Validator
from sg_support import VERIFIED

from slopguard.adapters.output.json_report import render_json
from slopguard.adapters.output.sarif import render_sarif
from slopguard.adapters.output.text import render_text
from slopguard.ports.report import CheckReport

HERE = Path(__file__).parent
UPDATE = os.environ.get("SLOPGUARD_UPDATE_GOLDEN") == "1"
HOSTILE = "evil-pkg\n"  # combined below with a hostile file name


async def _report() -> CheckReport:
    return await run_check({"requirements.txt": REQUIREMENTS})


def _golden(name: str, actual: str) -> None:
    path = HERE / name
    if UPDATE:
        path.write_text(actual, encoding="utf-8", newline="\n")
    assert actual == path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "render"),
    [
        ("report.txt", lambda r: render_text(r, verbose=True)),
        ("report.json", render_json),
        ("report.sarif", lambda r: render_sarif(r, "0.0.0-test")),
    ],
)
async def test_report_matches_golden(name: str, render: Callable[[CheckReport], str]) -> None:
    _golden(name, render(await _report()))


async def test_sarif_validates_against_the_recorded_schema() -> None:
    schema = json.loads(
        (VERIFIED / "github-actions" / "sarif-schema-2.1.0.json").read_text("utf-8")
    )
    document = json.loads(render_sarif(await _report(), "0.0.0-test"))
    errors = sorted(Draft7Validator(schema).iter_errors(document), key=str)
    assert not errors, errors[0].message if errors else ""


async def test_sarif_omits_allowed_packages_and_has_stable_fingerprints() -> None:
    first = json.loads(render_sarif(await _report(), "1"))
    second = json.loads(render_sarif(await _report(), "1"))
    results = first["runs"][0]["results"]
    assert all(r["level"] in {"error", "warning"} for r in results)
    assert [r["partialFingerprints"] for r in results] == [
        r["partialFingerprints"] for r in second["runs"][0]["results"]
    ]


async def test_hostile_paths_are_sanitised_in_every_format() -> None:
    hostile = "req\x1b[31mred\x07.txt"
    report = await run_check({hostile: HOSTILE})
    for text in (render_text(report), render_json(report), render_sarif(report, "1")):
        assert "\x1b" not in text
        assert "\x07" not in text
        assert "\\u001b" not in text
