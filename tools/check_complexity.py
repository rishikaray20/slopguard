"""Cyclomatic complexity gate: every function and method must stay below 10 (section 4).

xenon's rank thresholds cannot express "< 10" (rank B allows 10), so this checks radon's
per-block numbers directly. Classes are skipped: radon's class figure is an aggregate of
its methods, which are checked one by one.
"""

import sys
from pathlib import Path

from radon.complexity import cc_visit
from radon.visitors import Class

LIMIT = 10


def main(roots: list[str]) -> int:
    failures = []
    for root in roots:
        for path in sorted(Path(root).rglob("*.py")):
            for block in cc_visit(path.read_text(encoding="utf-8")):
                if isinstance(block, Class):
                    continue
                if block.complexity >= LIMIT:
                    failures.append(
                        f"{path}:{block.lineno}: {block.fullname} has CC {block.complexity}"
                    )
    sys.stdout.write("".join(f"{line}\n" for line in failures))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
