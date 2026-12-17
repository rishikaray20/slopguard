"""A fake ProcessRunner for resolver tests: replays results, records commands, runs nothing."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from slopguard.ports.resolving import ProcessResult

type Reply = ProcessResult | Callable[[Path], ProcessResult]


@dataclass
class FakeRunner:
    """Replays results in order and records every command (never runs anything)."""

    replies: list[Reply]
    programs: Mapping[str, str] = field(default_factory=dict)
    calls: list[tuple[list[str], Path, str]] = field(default_factory=list)

    def which(self, program: str) -> str | None:
        return self.programs.get(program)

    def run(
        self,
        argv: Sequence[str],
        cwd: Path,
        stdin: str = "",
        env: Mapping[str, str] | None = None,
    ) -> ProcessResult:
        del env
        self.calls.append((list(argv), cwd, stdin))
        reply = self.replies.pop(0)
        return reply(cwd) if callable(reply) else reply


def ok(stdout: str = "", stderr: str = "") -> ProcessResult:
    return ProcessResult(0, stdout, stderr)


def failed(stderr: str, stdout: str = "") -> ProcessResult:
    return ProcessResult(1, stdout, stderr)
