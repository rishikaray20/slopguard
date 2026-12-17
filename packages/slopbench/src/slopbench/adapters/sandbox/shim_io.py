"""Adapters used by the shim inside the sandbox.

* ``SocketEventSink``: posts each install event to the host collector (ADR 0010).
* ``FileOracle``: host-resolved answers (``oracle.jsonl``) plus snapshot name files.
* ``LocalWorkspace``: reads files strictly inside the workspace root.
"""

import json
import socket
import time
from pathlib import Path

from slopbench.adapters.events.codec import UNTRUSTED_PARSE_ERRORS, encode_event
from slopbench.domain.integrity import ShimEvent
from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.registry import Existence

MAX_WORKSPACE_FILE = 1024 * 1024
ACK_TIMEOUT = 2.0


class SocketEventSink:
    """Implements InstallEventSink: one event per connection to the host's AF_UNIX socket.

    The shim connects, sends the event, half-closes and waits for the collector's one-byte
    acknowledgement, so the event is recorded before the shim exits. ``timeout`` bounds the
    whole exchange, not each step. Any failure (no socket, no AF_UNIX, refused, timeout) is
    ignored: the host then sees the command's event as missing.
    """

    def __init__(self, path: str | None, timeout: float = ACK_TIMEOUT) -> None:
        self._path = path
        self._timeout = timeout

    def post(self, event: ShimEvent) -> None:
        family = getattr(socket, "AF_UNIX", None)  # absent on Windows builds of CPython
        if not self._path or family is None:
            return
        payload = encode_event(event)
        deadline = time.monotonic() + self._timeout
        try:
            with socket.socket(family, socket.SOCK_STREAM) as connection:
                connection.settimeout(_left(deadline))
                connection.connect(self._path)
                connection.settimeout(_left(deadline))
                connection.sendall(payload)
                connection.shutdown(socket.SHUT_WR)
                connection.settimeout(_left(deadline))
                connection.recv(1)
        except OSError:  # TimeoutError included
            return


def _left(deadline: float) -> float:
    """Seconds left before ``deadline``; past it, a timeout (an OSError, like the socket's)."""
    left = deadline - time.monotonic()
    if left <= 0:
        msg = "install event not acknowledged in time"
        raise TimeoutError(msg)
    return left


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
            except UNTRUSTED_PARSE_ERRORS:  # one bad line is skipped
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
        error is "missing", never a traceback that would lose the install event.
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
