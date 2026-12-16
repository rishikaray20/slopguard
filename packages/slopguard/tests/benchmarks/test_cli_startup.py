"""Section 5: CLI cold start < 300 ms (a fresh process running ``--version`` and ``check --help``).

Measured as wall time of the installed console script, so it includes interpreter start-up
(about 95 ms on the reference Windows machine). The median of several runs is asserted.
"""

import statistics
import subprocess
import sys
import time
from pathlib import Path

import pytest

COLD_START_BUDGET_MS = 300
RUNS = 7


def _script() -> Path:
    scripts = Path(sys.executable).parent
    for name in ("slopguard.exe", "slopguard"):
        if (scripts / name).exists():
            return scripts / name
    pytest.skip("slopguard console script not installed in this environment")


@pytest.mark.benchmark_gate
@pytest.mark.parametrize("argv", [["--version"], ["check", "--help"]])
def test_cold_start_under_budget(argv: list[str]) -> None:
    script = _script()
    timings = []
    for _ in range(RUNS):
        start = time.perf_counter()
        subprocess.run([script, *argv], capture_output=True, check=True)  # noqa: S603
        timings.append((time.perf_counter() - start) * 1000)
    median = statistics.median(timings)
    print(f"cold start {' '.join(argv)}: median {median:.0f} ms, max {max(timings):.0f} ms")  # noqa: T201
    assert median < COLD_START_BUDGET_MS
