"""A fake ProcessRunner for resolver tests: replays results, records commands, runs nothing."""

import json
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


MARKERS = {"python_version": "3.12", "sys_platform": "linux", "platform_system": "Linux"}


def inspected(*installed: tuple[str, str, Sequence[str]]) -> ProcessResult:
    """Return a ``pip inspect`` report: (name, version, requires_dist) per distribution."""
    items = [
        {"metadata": {"name": name, "version": version, "requires_dist": list(requires)}}
        for name, version, requires in installed
    ]
    return ok(json.dumps({"version": "1", "installed": items, "environment": MARKERS}))


def would_install(*specs: str) -> ProcessResult:
    """Return ``uv pip install --dry-run`` output (stderr) installing these specs."""
    if not specs:
        return ok(stderr="Checked 1 package in 1ms\nWould make no changes\n")
    plural = "" if len(specs) == 1 else "s"
    lines = "".join(f" + {spec}\n" for spec in specs)
    summary = f"Would install {len(specs)} package{plural}"
    return ok(stderr=f"Resolved {len(specs)} packages in 1ms\n{summary}\n{lines}")
