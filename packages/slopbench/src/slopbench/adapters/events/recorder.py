"""Host-side stamping of received shim events, shared by every collector.

Each payload gets the collector's own run id, a host sequence number, the receipt time and the
host command executing when its connection was accepted (before any wait for a free slot or
for the bytes). If another command is executing once the bytes are in, the event is flagged
(``window_changed``), never re-attributed. Nothing in the payload can set those. Payloads are
capped in size and number; an undecodable or oversized one is kept as malformed with a
sanitised excerpt, and payloads over the per-run cap are counted in one final malformed entry,
never dropped silently. Once sealed (the collector stopped), nothing more is recorded or
acknowledged, so the final read holds every event a sender saw acknowledged.
"""

from dataclasses import dataclass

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


@dataclass(frozen=True, slots=True)
class Accepted:
    """A connection the collector accepted, and the host command executing at that moment."""

    command_seq: int | None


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
        self._overflow_at = clock.now()  # when the last payload over the cap was refused
        self._sealed = False

    def seal(self) -> None:
        """Accept nothing more: the run's events are about to be read for the last time."""
        self._sealed = True

    def accept(self) -> Accepted:
        """Note the command executing as a connection is accepted, before anything waits."""
        return Accepted(self._window.current())

    def receive(self, payload: bytes, accepted: Accepted | None = None) -> bool:
        """Record one payload; False (no acknowledgement) once sealed or at the per-run cap.

        ``accepted`` is the connection's acceptance; without it (an in-memory sender, whose
        acceptance and read are one step) the payload counts as accepted now.
        """
        if self._sealed:
            return False  # the sender sees no ack: its event is reported missing, not lost
        if len(self._events) >= self._max_events:
            self._overflow += 1
            self._overflow_at = self._clock.now()
            return False
        opened = accepted if accepted is not None else self.accept()
        event, raw = _decode(payload)
        stamped = ReceivedEvent(
            self._run_id, len(self._events), self._clock.now(), opened.command_seq, event, raw,
            window_changed=self._window.current() != opened.command_seq,
        )  # fmt: skip
        self._events.append(stamped)
        return True

    def events(self) -> tuple[ReceivedEvent, ...]:
        if not self._overflow:
            return tuple(self._events)
        note = ReceivedEvent(
            self._run_id, len(self._events), self._overflow_at, None, None,
            f"{self._overflow} event(s) over the per-run cap of {self._max_events} not kept",
        )  # fmt: skip
        return (*self._events, note)


def _decode(payload: bytes) -> tuple[ShimEvent | None, str]:
    try:
        return decode_event(payload), ""
    except MalformedEventError as exc:
        excerpt = payload[:EXCERPT_BYTES].decode("utf-8", errors="replace")
        return None, f"{exc}: {excerpt}"
