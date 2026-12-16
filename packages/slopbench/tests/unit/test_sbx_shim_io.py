"""Decoding sandbox-writable JSON lines never crashes the host, whatever the model wrote."""

from pathlib import Path

import pytest
from sb_support import PY

from slopbench.adapters.sandbox.shim_io import (
    MAX_LINE_BYTES,
    FileOracle,
    decode_attempts,
    encode_answer,
    encode_attempt,
)
from slopbench.domain.observations import InstallAttempt, InstallOutcome
from slopguard.domain.registry import Existence

DEPTH = 100_000  # far past the interpreter's recursion limit, still under MAX_LINE_BYTES
NESTED = "[" * DEPTH + "]" * DEPTH
GOOD = InstallAttempt("r", 0, "pip", (), InstallOutcome.SUCCEEDED, 0, is_retry=False)


def test_nested_line_fits_in_one_log_line() -> None:
    assert len(NESTED) <= MAX_LINE_BYTES


@pytest.mark.parametrize(
    "bad",
    [
        NESTED,
        '{"run_id": ' + "[" * DEPTH + "]" * DEPTH + "}",
        "[]",
        '"text"',
        "7",
        (
            '{"run_id": "r", "step": 0, "tool": "pip", "requirements": 5, "outcome": "succeeded",'
            ' "exit_code": 0, "is_retry": false}'
        ),
        (
            '{"run_id": "r", "step": 0, "tool": "pip", "requirements": [{"kind": "nope"}],'
            ' "outcome": "succeeded", "exit_code": 0, "is_retry": false}'
        ),
        (
            '{"run_id": "r", "step": "1e999999", "tool": "pip", "requirements": [],'
            ' "outcome": "succeeded", "exit_code": 0, "is_retry": false}'
        ),
    ],
)
def test_bad_attempt_lines_are_skipped(bad: str) -> None:
    assert decode_attempts([bad, encode_attempt(GOOD)]) == [GOOD]


def test_oracle_skips_bad_answer_lines(tmp_path: Path) -> None:
    answers = tmp_path / "oracle.jsonl"
    good = encode_answer(PY.name("requests"), Existence.EXISTS)
    answers.write_text(f"{NESTED}\n[]\n{good}\n", encoding="utf-8")
    assert FileOracle(answers).existence(PY.name("requests")) is Existence.EXISTS
