"""Host-side install-event collector: one AF_UNIX stream server per run (ADR 0010).

The socket lives in the per-run host directory (``events/shim.sock``, socket mode 0666 so the
container's uid can connect, directory 0755) and is bind-mounted read-only into the container
at ``/events``. The container cannot write, rename or delete anything there; it can only
connect (docs/verification/event-channel.md). Each connection carries one event: the collector
reads at most ``MAX_EVENT_BYTES + 1`` bytes within ``READ_TIMEOUT`` seconds, hands them to the
shared ``EventRecorder`` (host stamps, caps, malformed handling) and answers with one byte, so
the shim exits only after its event is recorded. At most ``MAX_CONNECTIONS`` connections are
served at once. Closing stops accepting, waits for the connections in flight and then
acknowledges nothing more, so the events read afterwards are final.

POSIX only: CPython has no ``socket.AF_UNIX`` and no asyncio unix server on Windows.
"""

import asyncio
import contextlib
import socket
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Protocol, cast

from slopbench.adapters.events.codec import MAX_EVENT_BYTES
from slopbench.adapters.events.recorder import Accepted, EventRecorder
from slopbench.domain.integrity import ReceivedEvent
from slopbench.ports.sandbox import CommandWindow, SandboxUnavailableError
from slopguard.adapters.system.clock import SystemClock

SOCKET_NAME = "shim.sock"
CONTAINER_SOCKET = "/events/shim.sock"
READ_TIMEOUT = 2.0
MAX_CONNECTIONS = 16
DRAIN_TIMEOUT = 10.0  # how long closing waits for connections already accepted
MAX_SOCKET_PATH = 100  # sun_path holds 108 bytes on Linux and 104 on macOS
ACK = b"\x01"
UNSUPPORTED = (
    "the install-event collector needs a POSIX host: Linux, macOS or WSL2 "
    "(docs/verification/event-channel.md)"
)

type ServerStarter = Callable[..., Awaitable[asyncio.Server]]


class EventCollector(Protocol):
    async def start(self) -> None: ...

    def events(self) -> tuple[ReceivedEvent, ...]: ...

    async def close(self) -> None:
        """Stop accepting and finish what is in flight; ``events()`` is then final. Idempotent."""
        ...


type CollectorFactory = Callable[[str, CommandWindow, Path], EventCollector]


def unix_server_starter() -> ServerStarter | None:
    """Return asyncio's unix server factory, or None where unix sockets are unavailable."""
    if getattr(socket, "AF_UNIX", None) is None:
        return None
    return cast("ServerStarter | None", getattr(asyncio, "start_unix_server", None))


async def read_payload(reader: asyncio.StreamReader, cap: int = MAX_EVENT_BYTES) -> bytes:
    """Read until EOF, keeping at most ``cap + 1`` bytes (one more marks it oversized)."""
    data = bytearray()
    while len(data) <= cap and (chunk := await reader.read(cap + 1 - len(data))):
        data += chunk
    return bytes(data)


class UnixEventCollector:
    """Implements EventCollector with an asyncio unix stream server."""

    def __init__(self, recorder: EventRecorder, path: Path) -> None:
        self._recorder = recorder
        self._path = path
        self._server: asyncio.Server | None = None
        self._gate = asyncio.Semaphore(MAX_CONNECTIONS)
        self._handlers: set[asyncio.Task[object]] = set()

    async def start(self) -> None:
        starter = unix_server_starter()
        if starter is None:
            raise SandboxUnavailableError(UNSUPPORTED)
        if len(str(self._path)) > MAX_SOCKET_PATH:
            msg = f"event socket path is longer than {MAX_SOCKET_PATH} characters: {self._path}"
            raise SandboxUnavailableError(msg)
        self._path.parent.mkdir(mode=0o755, exist_ok=True)
        self._path.parent.chmod(0o755)  # the container's uid must be able to search it
        self._server = await starter(self.serve, path=str(self._path))
        self._path.chmod(0o666)  # connect() needs write permission on the socket (unix(7))

    async def serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Handle one connection: one event in, one acknowledgement byte out.

        The executing command is read first, before waiting for one of the ``MAX_CONNECTIONS``
        slots or for the bytes: the event belongs to the command it was sent during.
        """
        accepted = self._recorder.accept()
        handler = asyncio.current_task()
        tracked: set[asyncio.Task[object]] = {handler} if handler is not None else set()
        self._handlers |= tracked  # close() waits for it
        try:
            await self._handle(reader, writer, accepted)
        finally:
            self._handlers -= tracked

    async def _handle(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, accepted: Accepted
    ) -> None:
        async with self._gate:
            try:
                try:
                    payload = await asyncio.wait_for(read_payload(reader), READ_TIMEOUT)
                except TimeoutError:
                    payload = b""  # recorded as malformed: nothing complete arrived in time
                if self._recorder.receive(payload, accepted):
                    writer.write(ACK)
                    await writer.drain()
            except OSError:
                pass  # the sender went away; whatever was recorded stays
            finally:
                writer.close()
                with contextlib.suppress(OSError):
                    await writer.wait_closed()

    def events(self) -> tuple[ReceivedEvent, ...]:
        return self._recorder.events()

    async def close(self) -> None:
        """Stop accepting, let accepted connections finish, then acknowledge nothing more.

        After this the recorder's events are final (ADR 0010, amendment 1). A connection still
        unfinished after ``DRAIN_TIMEOUT`` gets no acknowledgement: its event shows as missing.
        """
        server, self._server = self._server, None
        if server is not None:
            server.close()
        pending = self._handlers - {asyncio.current_task()}
        if pending:
            await asyncio.wait(pending, timeout=DRAIN_TIMEOUT)
        self._recorder.seal()
        if server is not None:
            await server.wait_closed()
        self._path.unlink(missing_ok=True)


def unix_collector(run_id: str, window: CommandWindow, directory: Path) -> EventCollector:
    """Default CollectorFactory: a unix socket server in ``directory``."""
    recorder = EventRecorder(run_id, window, SystemClock())
    return UnixEventCollector(recorder, directory / SOCKET_NAME)
