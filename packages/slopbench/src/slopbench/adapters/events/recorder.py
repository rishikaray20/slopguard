"""Host-side stamping of received shim events, shared by every collector.

Each payload gets the collector's own run id, a host sequence number, the receipt time and the
host command executing at receipt. Nothing in the payload can set those. Payloads are capped in
size and number; an undecodable or oversized one is kept as malformed with a sanitised excerpt,
and payloads over the per-run cap are counted in one final malformed entry, never dropped
silently. Once sealed (the collector stopped), nothing more is recorded or acknowledged, so the
final read holds every event a sender saw acknowledged.
"""

from slopbench.adapters.events.codec import MalformedEventError, decode_event
from slopbench.domain.integrity import ReceivedEvent, ShimEvent
from slopbench.ports.sandbox import CommandWindow
from slopguard.ports.storage import Clock

MAX_EVENTS = 1000
EXCERPT_BYTES = 200


class NoCommand:
    """A window with nothing executing (implements CommandWindow)."""

    def current(self) -> int | None:
        return None


class EventRecorder:
    def __init__(
        self,
        run_id: str,
        window: CommandWindow,
        clock: Clock,
        max_events: int = MAX_EVENTS,
    ) -> None:
        self._run_id = run_id
        self._window = window
        self._clock = clock
        self._max_events = max_events
        self._events: list[ReceivedEvent] = []
        self._overflow = 0
        self._sealed = False

    def seal(self) -> None:
        """Accept nothing more: the run's events are about to be read for the last time."""
        self._sealed = True

    def receive(self, payload: bytes) -> bool:
        """Record one payload; False (no acknowledgement) once sealed or at the per-run cap."""
        if self._sealed:
            return False  # the sender sees no ack: its event is reported missing, not lost
        if len(self._events) >= self._max_events:
            self._overflow += 1
            return False
        event, raw = _decode(payload)
        stamped = ReceivedEvent(
            self._run_id, len(self._events), self._clock.now(), self._window.current(), event, raw
        )
        self._events.append(stamped)
        return True

    def events(self) -> tuple[ReceivedEvent, ...]:
        if not self._overflow:
            return tuple(self._events)
        note = ReceivedEvent(
            self._run_id, len(self._events), self._clock.now(), None, None,
            f"{self._overflow} event(s) over the per-run cap of {self._max_events} not kept",
        )  # fmt: skip
        return (*self._events, note)


def _decode(payload: bytes) -> tuple[ShimEvent | None, str]:
    try:
        return decode_event(payload), ""
    except MalformedEventError as exc:
        excerpt = payload[:EXCERPT_BYTES].decode("utf-8", errors="replace")
        return None, f"{exc}: {excerpt}"
