"""Time resolver mode against the real package managers (network; nothing is installed).

Runs each resolver on well-known packages in an empty temporary project and prints the median
and worst wall time per tool. Not part of the gates: it needs the tools on PATH and the public
registries. Results go into docs/performance.md by hand.

    uv run python tools/bench_resolvers.py [runs]
"""

import statistics
import sys
import tempfile
import time
from pathlib import Path

from slopguard.application.check import collect
from slopguard.bootstrap.cli import parsers
from slopguard.bootstrap.resolving import install_resolution
from slopguard.ports.report import Location

COMMANDS = (
    ["pip", "install", "requests"],
    ["uv", "pip", "install", "anyio"],
    ["npm", "install", "express@4"],
)


def _time(argv: list[str], project: Path) -> tuple[float, int]:
    request = next(r for c in parsers().commands if (r := c.parse(argv)) is not None)
    collected = collect({}, parsers().manifests)
    for requirement in request.requirements:
        collected.add(requirement, Location("command line"))
    start = time.perf_counter()
    result = install_resolution(project).resolve(request, collected.by_requirement, [])
    elapsed = (time.perf_counter() - start) * 1000
    if result.notice:
        sys.exit(f"{' '.join(argv)}: resolution skipped ({result.notice})")
    return elapsed, len(result.transitive)


def main(runs: int) -> None:
    with tempfile.TemporaryDirectory(prefix="slopguard-bench-") as work:
        for argv in COMMANDS:
            timings = [_time(argv, Path(work)) for _ in range(runs)]
            values = [t for t, _ in timings]
            print(
                f"{' '.join(argv)}: {timings[0][1]} dependencies, runs {runs}, "
                f"median {statistics.median(values):.0f} ms, max {max(values):.0f} ms"
            )


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 5)
