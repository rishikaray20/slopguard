"""The install-event channel (ADR 0010): host stamping, caps, acknowledgement, attribution.

The recorder and the connection handler run on every platform. The real AF_UNIX collector and
the shim's socket sink need a POSIX host; those tests are skipped on Windows (CI runs Linux).
The same contract runs against the in-memory channel of the fake sandbox and the real one.
"""

import asyncio
import contextlib
import shutil
import socket
import stat
import tempfile
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest
from sb_support import Window

from slopbench.adapters.events.codec import MAX_EVENT_BYTES, encode_event
from slopbench.adapters.events.recorder import EventRecorder
from slopbench.adapters.fakes.sandbox import FakeState, MemoryEventSink
from slopbench.adapters.sandbox import event_collector
from slopbench.adapters.sandbox.event_collector import (
    ACK,
    UnixEventCollector,
    read_payload,
    unix_collector,
    unix_server_starter,
)
from slopbench.adapters.sandbox.shim_io import SocketEventSink
from slopbench.domain.integrity import ReceivedEvent, ShimEvent
from slopbench.domain.observations import InstallOutcome
from slopbench.ports.sandbox import SandboxUnavailableError
from slopguard.adapters.memory.fakes import FixedClock

NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)
EVENT = ShimEvent("pip", ("pip", "install", "x"), (), InstallOutcome.SUCCEEDED, 0)
POSIX = pytest.mark.skipif(
    unix_server_starter() is None,
    reason="AF_UNIX and asyncio unix servers are unavailable on this host (Windows); CI runs Linux",
)


def recorder(window: Window | None = None, max_events: int = 1000) -> EventRecorder:
    return EventRecorder("run-1", window or Window(), FixedClock(NOW), max_events)


def test_the_host_stamps_every_event_and_ignores_claims_in_the_payload() -> None:
    window = Window(3)
    rec = recorder(window)
    claim = encode_event(EVENT)[:-1] + b',"run_id":"other","seq":99,"step":7,"is_retry":true}'
    assert rec.receive(claim)
    window.seq = None
    assert rec.receive(encode_event(EVENT))
    first, second = rec.events()
    assert (first.run_id, first.seq, first.command_seq, first.received_at) == ("run-1", 0, 3, NOW)
    assert first.event == EVENT
    assert (second.seq, second.command_seq) == (1, None)


def test_oversized_and_undecodable_payloads_are_kept_as_malformed() -> None:
    rec = recorder()
    rec.receive(b"{" + b"x" * MAX_EVENT_BYTES + b"\x1b[31m")
    rec.receive(b"\x00\x1b]0;title\x07")
    oversized, junk = rec.events()
    assert oversized.event is None
    assert oversized.raw.startswith("oversized event")
    assert junk.event is None
    assert "\x1b" not in junk.raw
    assert len(oversized.raw) <= 200


def test_payloads_over_the_per_run_cap_are_counted_not_kept() -> None:
    rec = recorder(max_events=2)
    assert all(rec.receive(encode_event(EVENT)) for _ in range(2))
    assert not rec.receive(encode_event(EVENT))
    assert not rec.receive(b"junk")
    *kept, note = rec.events()
    assert len(kept) == 2
    assert (note.seq, note.event, note.command_seq) == (2, None, None)
    assert "2 event(s) over the per-run cap of 2" in note.raw


class Writer:
    """Stands in for an asyncio.StreamWriter."""

    def __init__(self) -> None:
        self.data = bytearray()
        self.closed = False

    def write(self, data: bytes) -> None:
        self.data += data

    async def drain(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True

    async def wait_closed(self) -> None:
        return None


async def serve(collector: UnixEventCollector, data: bytes, *, eof: bool = True) -> Writer:
    reader = asyncio.StreamReader()
    reader.feed_data(data)
    if eof:
        reader.feed_eof()
    writer = Writer()
    await collector.serve(reader, cast("asyncio.StreamWriter", writer))
    assert writer.closed
    return writer


async def test_one_connection_is_one_event_and_one_ack(tmp_path: Path) -> None:
    rec = recorder(Window(0))
    collector = UnixEventCollector(rec, tmp_path / "shim.sock")
    assert bytes((await serve(collector, encode_event(EVENT))).data) == ACK
    assert [e.event for e in collector.events()] == [EVENT]


async def test_a_stalled_sender_is_cut_off_and_recorded_as_malformed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(event_collector, "READ_TIMEOUT", 0.05)
    collector = UnixEventCollector(recorder(), tmp_path / "shim.sock")
    await serve(collector, b'{"tool": "pip"', eof=False)
    (stalled,) = collector.events()
    assert stalled.event is None


async def test_no_ack_once_the_cap_is_reached(tmp_path: Path) -> None:
    collector = UnixEventCollector(recorder(max_events=1), tmp_path / "shim.sock")
    assert bytes((await serve(collector, encode_event(EVENT))).data) == ACK
    assert bytes((await serve(collector, encode_event(EVENT))).data) == b""


async def test_reads_stop_one_byte_past_the_cap() -> None:
    reader = asyncio.StreamReader()
    reader.feed_data(b"x" * 100)
    reader.feed_eof()
    assert len(await read_payload(reader, cap=10)) == 11


async def test_closing_an_unstarted_collector_is_harmless(tmp_path: Path) -> None:
    collector = unix_collector("run-1", Window(), tmp_path / "missing")
    await collector.close()


@pytest.fixture
def short_dir() -> Iterator[Path]:
    """Return a directory with a short path: sun_path holds about 100 bytes."""
    root = "/tmp" if Path("/tmp").is_dir() else None  # noqa: S108 - socket paths must be short
    path = Path(tempfile.mkdtemp(prefix="sbev-", dir=root))
    yield path
    shutil.rmtree(path, ignore_errors=True)


@POSIX
async def test_the_real_collector_serves_the_shim_sink(short_dir: Path) -> None:
    window = Window(5)
    collector = UnixEventCollector(recorder(window), short_dir / "events" / "shim.sock")
    await collector.start()
    try:
        socket_path = short_dir / "events" / "shim.sock"
        assert stat.S_IMODE(socket_path.stat().st_mode) == 0o666
        assert stat.S_IMODE(socket_path.parent.stat().st_mode) == 0o755
        assert stat.S_ISSOCK(socket_path.stat().st_mode)
        await asyncio.to_thread(SocketEventSink(str(socket_path)).post, EVENT)
        (received,) = collector.events()  # recorded before the sink returned (the ack)
        assert (received.command_seq, received.event) == (5, EVENT)
    finally:
        await collector.close()
    assert not (short_dir / "events" / "shim.sock").exists()


@POSIX
async def test_a_socket_path_that_is_too_long_is_refused(short_dir: Path) -> None:
    collector = UnixEventCollector(recorder(), short_dir / ("d" * 120) / "shim.sock")
    with pytest.raises(SandboxUnavailableError, match="longer than"):
        await collector.start()


def test_the_sink_ignores_a_missing_collector(tmp_path: Path) -> None:
    SocketEventSink(None).post(EVENT)  # no socket configured
    SocketEventSink(str(tmp_path / "absent.sock"), timeout=0.1).post(EVENT)  # nobody listening


@dataclass
class Channel:
    post: Callable[[ShimEvent], Awaitable[None]]
    send: Callable[[bytes], Awaitable[None]]
    events: Callable[[], tuple[ReceivedEvent, ...]]
    window: Window


@contextlib.asynccontextmanager
async def memory_channel(_: Path) -> AsyncIterator[Channel]:
    window = Window()
    state = FakeState(recorder=recorder(window))
    sink = MemoryEventSink(state)

    async def post(event: ShimEvent) -> None:
        sink.post(event)

    async def send(payload: bytes) -> None:
        state.post(payload)

    yield Channel(post, send, state.events, window)


def _send_raw(path: str, payload: bytes) -> None:
    family = getattr(socket, "AF_UNIX", 0)
    with socket.socket(family, socket.SOCK_STREAM) as connection:
        connection.settimeout(5)
        connection.connect(path)
        connection.sendall(payload)
        connection.shutdown(socket.SHUT_WR)
        connection.recv(1)


@contextlib.asynccontextmanager
async def unix_channel(directory: Path) -> AsyncIterator[Channel]:
    window = Window()
    path = directory / "events" / "shim.sock"
    collector = UnixEventCollector(recorder(window), path)
    await collector.start()

    async def post(event: ShimEvent) -> None:
        await asyncio.to_thread(SocketEventSink(str(path)).post, event)

    async def send(payload: bytes) -> None:
        await asyncio.to_thread(_send_raw, str(path), payload)

    try:
        yield Channel(post, send, collector.events, window)
    finally:
        await collector.close()


CHANNELS = [
    pytest.param(memory_channel, id="memory"),
    pytest.param(unix_channel, id="unix", marks=POSIX),
]
type ChannelFactory = Callable[[Path], contextlib.AbstractAsyncContextManager[Channel]]


@pytest.mark.parametrize("open_channel", CHANNELS)
async def test_the_channel_contract(open_channel: ChannelFactory, short_dir: Path) -> None:
    async with open_channel(short_dir) as channel:
        channel.window.seq = 2
        await channel.post(EVENT)
        channel.window.seq = None
        await channel.send(b"\xff not an event")
        await channel.send(encode_event(EVENT)[:-1] + b',"run_id":"forged"}')
        first, second, third = channel.events()
    assert [e.run_id for e in (first, second, third)] == ["run-1"] * 3
    assert [e.seq for e in (first, second, third)] == [0, 1, 2]
    assert (first.command_seq, first.event, first.received_at) == (2, EVENT, NOW)
    assert (second.command_seq, second.event) == (None, None)
    assert third.event == EVENT
