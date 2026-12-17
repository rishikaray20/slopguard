"""Decoding sandbox-supplied event bytes and oracle lines never crashes the host."""

from pathlib import Path

import pytest
from sb_support import PY

from slopbench.adapters.events.codec import (
    MAX_EVENT_BYTES,
    MalformedEventError,
    decode_event,
    encode_event,
)
from slopbench.adapters.sandbox.shim_io import FileOracle, encode_answer
from slopbench.domain.integrity import ShimEvent
from slopbench.domain.observations import InstallOutcome
from slopguard.domain.registry import Existence

DEPTH = 100_000  # far past the interpreter's recursion limit, still under MAX_EVENT_BYTES * 4
NESTED = "[" * DEPTH + "]" * DEPTH
GOOD = ShimEvent("pip", ("pip", "install", "x"), (), InstallOutcome.SUCCEEDED, 0)
FIELDS = '"tool": "pip", "argv": ["pip"], "outcome": "succeeded"'


@pytest.mark.parametrize(
    "bad",
    [
        b"[" * 30_000 + b"]" * 30_000,
        b'{"tool": ' + b"[" * 30_000 + b"]" * 30_000 + b"}",
        b"[]",
        b'"text"',
        b"7",
        b"",
        b"\xff\xfe not utf-8",
        ("{" + FIELDS + ', "requirements": 5, "exit_code": 0}').encode(),
        ("{" + FIELDS + ', "requirements": [{"kind": "nope"}], "exit_code": 0}').encode(),
        ("{" + FIELDS + ', "requirements": [], "exit_code": true}').encode(),
        ("{" + FIELDS + ', "requirements": [], "exit_code": "0"}').encode(),
        b'{"tool": "pip", "argv": [1], "outcome": "succeeded", "requirements": [], "exit_code": 0}',
        b'{"tool": "pip", "argv": [], "outcome": "maybe", "requirements": [], "exit_code": 0}',
        b'{"tool": "pip"}',
        encode_event(GOOD) + b" " * MAX_EVENT_BYTES,
    ],
)
def test_bad_event_payloads_are_malformed(bad: bytes) -> None:
    with pytest.raises(MalformedEventError):
        decode_event(bad)


def test_good_event_round_trips() -> None:
    assert decode_event(encode_event(GOOD)) == GOOD


def test_oracle_skips_bad_answer_lines(tmp_path: Path) -> None:
    answers = tmp_path / "oracle.jsonl"
    good = encode_answer(PY.name("requests"), Existence.EXISTS)
    answers.write_text(f"{NESTED}\n[]\n{good}\n", encoding="utf-8")
    assert FileOracle(answers).existence(PY.name("requests")) is Existence.EXISTS
