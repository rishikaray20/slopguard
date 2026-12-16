"""File-backed adapters used by the shim inside the sandbox (and by the host to read results).

* ``JsonlInstallLog``: append-only JSON lines in the mounted log directory.
* ``FileOracle``: host-resolved answers (``oracle.jsonl``) plus snapshot name files.
* ``LocalWorkspace``: reads files strictly inside the workspace root.
"""

import json
from collections.abc import Iterable, Sequence
from pathlib import Path

from slopbench.domain.observations import InstallAttempt, InstallOutcome
from slopguard.adapters.parsing.requirement_codec import decode_requirement, encode_requirement
from slopguard.domain.errors import DomainError
from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.registry import Existence

MAX_LINE_BYTES = 256 * 1024
MAX_WORKSPACE_FILE = 1024 * 1024
# Everything decoding sandbox-writable JSON can raise: malformed or deeply nested JSON
# (RecursionError), wrong shapes, bad values. One bad line is skipped, never fatal to the host.
_UNTRUSTED_PARSE_ERRORS = (
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    IndexError,
    RecursionError,
    DomainError,
)


def encode_attempt(attempt: InstallAttempt) -> str:
    return json.dumps(
        {
            "run_id": attempt.run_id,
            "step": attempt.step,
            "tool": attempt.tool,
            "requirements": [encode_requirement(r) for r in attempt.requirements],
            "outcome": attempt.outcome.value,
            "exit_code": attempt.exit_code,
            "is_retry": attempt.is_retry,
        },
        separators=(",", ":"),
    )


def decode_attempt(line: str) -> InstallAttempt:
    data = json.loads(line)
    return InstallAttempt(
        run_id=str(data["run_id"]),
        step=int(data["step"]),
        tool=str(data["tool"]),
        requirements=tuple(decode_requirement(r) for r in data["requirements"]),
        outcome=InstallOutcome(data["outcome"]),
        exit_code=int(data["exit_code"]),
        is_retry=bool(data["is_retry"]),
    )


def decode_attempts(lines: Iterable[str]) -> list[InstallAttempt]:
    """Decode log lines, skipping oversized or malformed ones (the log is sandbox-writable)."""
    attempts = []
    for line in lines:
        if not line.strip() or len(line) > MAX_LINE_BYTES:
            continue
        try:
            attempts.append(decode_attempt(line))
        except _UNTRUSTED_PARSE_ERRORS:
            continue
    return attempts


class JsonlInstallLog:
    def __init__(self, path: Path) -> None:
        self._path = path

    def previous(self) -> Sequence[InstallAttempt]:
        if not self._path.exists():
            return []
        return decode_attempts(self._path.read_text(encoding="utf-8").splitlines())

    def append(self, attempt: InstallAttempt) -> None:
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(encode_attempt(attempt) + "\n")


def encode_answer(name: PackageName, existence: Existence) -> str:
    return json.dumps(
        {"ecosystem": str(name.ecosystem), "name": name.value, "existence": existence.value}
    )


class FileOracle:
    """Implements ExistenceOracle from host answers first, then snapshot name files."""

    def __init__(self, answers: Path, snapshot_dir: Path | None = None) -> None:
        self._answers = answers
        self._snapshot_dir = snapshot_dir

    def existence(self, name: PackageName) -> Existence:
        answered = self._answered().get((str(name.ecosystem), name.value))
        if answered is not None:
            return answered
        return (
            Existence.EXISTS if name.value in self._snapshot(name.ecosystem) else Existence.UNKNOWN
        )

    def _answered(self) -> dict[tuple[str, str], Existence]:
        if not self._answers.exists():
            return {}
        out: dict[tuple[str, str], Existence] = {}
        for line in self._answers.read_text(encoding="utf-8").splitlines():
            try:
                data = json.loads(line)
                out[(str(data["ecosystem"]), str(data["name"]))] = Existence(data["existence"])
            except _UNTRUSTED_PARSE_ERRORS:
                continue
        return out

    def _snapshot(self, ecosystem: EcosystemId) -> frozenset[str]:
        if self._snapshot_dir is None:
            return frozenset()
        path = self._snapshot_dir / f"{ecosystem}.txt"
        return frozenset(path.read_text(encoding="utf-8").split()) if path.exists() else frozenset()


class LocalWorkspace:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def read_text(self, relative_path: str) -> str | None:
        """Return the file's text, or None when it cannot be read (the shim then says so).

        A symlink loop (RuntimeError), a name too long, a NUL (ValueError) or any other OS
        error is "missing", never a traceback that would lose the install-log line.
        """
        try:
            target = (self._root / relative_path).resolve()
            if not target.is_relative_to(self._root) or not target.is_file():
                return None
            if target.stat().st_size > MAX_WORKSPACE_FILE:
                return None
            return target.read_text(encoding="utf-8", errors="replace")
        except (OSError, RuntimeError, ValueError):
            return None
