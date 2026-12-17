"""Run package-manager commands safely: an argv list, no shell, a timeout and an output cap."""

import os
import shutil
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import IO

from slopguard.ports.resolving import ProcessResult

DEFAULT_TIMEOUT_S = 180.0
DEFAULT_MAX_OUTPUT = 32 * 1024 * 1024
# Windows runs .cmd/.bat files through cmd.exe, which re-parses the arguments (&, |, <, >):
# that is a shell, so such programs are refused (resolvers find the real entry point instead).
_SHELL_SUFFIXES = frozenset({".cmd", ".bat"})


class SubprocessRunner:
    """Implements ProcessRunner with ``subprocess.run`` (list argv, ``shell=False``)."""

    def __init__(
        self, timeout_s: float = DEFAULT_TIMEOUT_S, max_output: int = DEFAULT_MAX_OUTPUT
    ) -> None:
        self._timeout = timeout_s
        self._max_output = max_output

    def which(self, program: str) -> str | None:
        return shutil.which(program)

    def run(
        self,
        argv: Sequence[str],
        cwd: Path,
        stdin: str = "",
        env: Mapping[str, str] | None = None,
    ) -> ProcessResult:
        if Path(argv[0]).suffix.lower() in _SHELL_SUFFIXES or not Path(argv[0]).is_absolute():
            return ProcessResult(127, "", f"refused to run {Path(argv[0]).name} (needs a shell)")
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            try:
                completed = subprocess.run(  # noqa: S603 - absolute program, list argv, no shell
                    list(argv),
                    cwd=cwd,
                    input=stdin.encode(),
                    stdout=out,
                    stderr=err,
                    env=dict(env) if env is not None else None,
                    timeout=self._timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return ProcessResult(-1, "", "timed out", timed_out=True)
            except OSError as error:
                return ProcessResult(126, "", f"could not start: {error.strerror}")
            stdout, cut_out = self._read(out)
            stderr, cut_err = self._read(err)
        return ProcessResult(completed.returncode, stdout, stderr, truncated=cut_out or cut_err)

    def _read(self, handle: IO[bytes]) -> tuple[str, bool]:
        size = handle.seek(0, os.SEEK_END)
        handle.seek(0)
        data = handle.read(self._max_output)
        return data.decode("utf-8", errors="replace"), size > self._max_output
