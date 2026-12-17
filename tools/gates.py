"""Single source of truth for the quality gates (section 4), runnable without make.

Usage: ``uv run python tools/gates.py [GATE ...]``; with no argument every gate runs.
Commands are argv lists run without a shell.
"""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ["packages/slopguard/src", "packages/slopbench/src"]
TESTS = ["packages/slopguard/tests", "packages/slopbench/tests"]
LAYERS = "*/domain/*,*/application/*"
JSCPD_DIR = ROOT / "tools" / "jscpd"
JSCPD_BIN = JSCPD_DIR / "node_modules" / "jscpd" / "bin" / "jscpd"
JSCPD_LOCK = JSCPD_DIR / "package-lock.json"
# Written after a successful `npm ci`; holds the sha256 of the lockfile that was installed.
JSCPD_MARKER = JSCPD_DIR / "node_modules" / ".slopguard-lock.sha256"


MAX_ECHO = 200


def run(argv: Sequence[str], cwd: Path = ROOT) -> int:
    shown = " ".join(argv)
    if len(shown) > MAX_ECHO:
        shown = f"{shown[:MAX_ECHO]} ... ({len(argv)} args)"
    print("$", shown, flush=True)
    return subprocess.run(list(argv), cwd=cwd, check=False).returncode  # noqa: S603


def _all_ok(*codes: int) -> int:
    return next((c for c in codes if c != 0), 0)


def lint() -> int:
    return _all_ok(
        run(["ruff", "check", "."]),
        run(["ruff", "format", "--check", "."]),
        run([sys.executable, "tools/check_function_length.py", *SRC, *TESTS]),
    )


def typecheck() -> int:
    return run(["mypy", *SRC, *TESTS, "tools"])


def coverage() -> int:
    return _all_ok(
        # Timing gates are meaningless under coverage tracing; they run in the bench gate.
        run(
            ["pytest", "-m", "not benchmark_gate", "--cov", "--cov-report=term", "--cov-report=xml"]
        ),
        run(["coverage", "report", "--fail-under=85", f"--include={LAYERS}"]),
    )


def bench() -> int:
    return run(
        ["pytest", "packages/slopguard/tests/benchmarks", "-m", "benchmark_gate", "-s", "-q"]
    )


def architecture() -> int:
    return run(["lint-imports"])


def deadcode() -> int:
    return run(["vulture"])


def deps() -> int:
    return _all_ok(
        run(["deptry", "src"], cwd=ROOT / "packages/slopguard"),
        run(["deptry", "src"], cwd=ROOT / "packages/slopbench"),
    )


def complexity() -> int:
    # Spec: cyclomatic complexity < 10. Rank B is CC 6-10, so every block and every module
    # average must stay <= B; the whole codebase must average A (<= 5).
    flags = ["--max-absolute", "B", "--max-modules", "B", "--max-average", "A"]
    # B still allows 10, so the strict check (CC < 10) also covers the tests and tools/.
    strict = [sys.executable, "tools/check_complexity.py", *SRC, *TESTS, "tools"]
    return _all_ok(run(["xenon", *flags, *SRC]), run(strict))


def _lock_digest() -> str:
    return hashlib.sha256(JSCPD_LOCK.read_bytes()).hexdigest()


def _jscpd_installed() -> bool:
    """Tell whether node_modules was installed by `npm ci` from the current lockfile."""
    if not (JSCPD_BIN.is_file() and JSCPD_MARKER.is_file()):
        return False
    return JSCPD_MARKER.read_text(encoding="ascii").strip() == _lock_digest()


def _install_jscpd(npm: str) -> int:
    """`npm ci` deletes node_modules and reinstalls it from the lockfile's integrity hashes."""
    flags = ["--ignore-scripts", "--no-audit", "--no-fund", "--prefix", "tools/jscpd"]
    digest = _lock_digest()  # hash before installing, so a lockfile edited meanwhile re-installs
    code = run([npm, "ci", *flags])
    if code == 0:
        JSCPD_MARKER.write_text(digest + "\n", encoding="ascii")
    return code


def duplication() -> int:
    """Run jscpd from tools/jscpd/package-lock.json (integrity hashes), without npm scripts."""
    npm, node = shutil.which("npm"), shutil.which("node")
    if npm is None or node is None:
        print("duplication: node/npm not found; this gate runs in CI (see DEFERRED.md)")
        return 0
    if not _jscpd_installed() and (code := _install_jscpd(npm)):
        return code
    flags = ["--threshold", "3", "--min-lines", "8", "--format", "python"]
    return run([node, str(JSCPD_BIN), *flags, "--reporters", "console", *SRC, *TESTS])


def audit() -> int:
    uv = shutil.which("uv") or "uv"
    with tempfile.TemporaryDirectory() as tmp:
        reqs = Path(tmp) / "requirements.txt"
        export = ["--locked", "--no-dev", "--no-emit-workspace", "--format", "requirements-txt"]
        code = run([uv, "export", *export, "-o", str(reqs)])
        # --disable-pip: the export is fully pinned and hashed, so pip-audit audits it as-is
        # instead of creating a venv and upgrading unpinned pip/setuptools/wheel from PyPI.
        audit_flags = ["--strict", "--require-hashes", "--disable-pip"]
        return code or run(["pip-audit", *audit_flags, "-r", str(reqs)])


_SECRETS_BATCH = 150


def secrets() -> int:
    listed = subprocess.run(
        # tracked plus untracked-but-not-ignored files, so new files are scanned before commit
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    # Batches keep each command line under Windows' 32,767-character limit.
    batches = [listed[i : i + _SECRETS_BATCH] for i in range(0, len(listed), _SECRETS_BATCH)]
    hook = ["detect-secrets-hook", "--baseline", ".secrets.baseline"]
    return max((run([*hook, *batch]) for batch in batches), default=0)


def workflows() -> int:
    targets = [str(p.relative_to(ROOT)) for p in (ROOT / ".github/workflows").glob("*.yml")]
    if (ROOT / "action.yml").exists():
        targets.append("action.yml")
    targets.extend(
        str(p.relative_to(ROOT)) for p in sorted((ROOT / "docs" / "examples").glob("*.yml"))
    )
    return run(["zizmor", "--offline", "--min-severity", "low", *targets])


def dockerfile() -> int:
    hadolint = shutil.which("hadolint")
    if hadolint is None:
        print("dockerfile: hadolint not installed; this gate runs in CI (see DEFERRED.md)")
        return 0
    return run([hadolint, "sandbox/Dockerfile"])


GATES: dict[str, Callable[[], int]] = {
    "lint": lint,
    "typecheck": typecheck,
    "architecture": architecture,
    "deadcode": deadcode,
    "deps": deps,
    "complexity": complexity,
    "coverage": coverage,
    "bench": bench,
    "duplication": duplication,
    "audit": audit,
    "secrets": secrets,
    "workflows": workflows,
    "dockerfile": dockerfile,
}


def main(argv: Sequence[str]) -> int:
    os.environ.setdefault("PYTHONUTF8", "1")
    selected = list(argv) or list(GATES)
    unknown = [g for g in selected if g not in GATES]
    if unknown:
        print(f"unknown gate(s): {unknown}; choose from {sorted(GATES)}")
        return 2
    failed = [g for g in selected if GATES[g]() != 0]
    print("FAILED: " + ", ".join(failed) if failed else "all gates passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
