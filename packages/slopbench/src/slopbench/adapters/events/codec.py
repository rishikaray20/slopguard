"""JSON form of a shim event (one per connection). Decoding is for untrusted bytes."""

import json

from slopbench.domain.integrity import ShimEvent
from slopbench.domain.observations import InstallOutcome
from slopguard.adapters.parsing.requirement_codec import decode_requirement, encode_requirement
from slopguard.domain.errors import DomainError

MAX_EVENT_BYTES = 64 * 1024
# Everything decoding sandbox-supplied JSON can raise (deep nesting raises RecursionError;
# invalid UTF-8 raises UnicodeDecodeError, a ValueError). A bad payload is malformed, never fatal.
UNTRUSTED_PARSE_ERRORS = (
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    IndexError,
    RecursionError,
    DomainError,
)


class MalformedEventError(ValueError):
    """The payload is not a shim event."""


def encode_event(event: ShimEvent) -> bytes:
    data = {
        "tool": event.tool,
        "argv": list(event.argv),
        "requirements": [encode_requirement(r) for r in event.requirements],
        "outcome": event.outcome.value,
        "exit_code": event.exit_code,
    }
    return json.dumps(data, separators=(",", ":")).encode("utf-8")


def _typed[T](data: dict[str, object], key: str, kind: type[T]) -> T:
    value = data[key]
    if not isinstance(value, kind) or isinstance(value, bool):
        msg = f"event field {key!r} has the wrong type"
        raise MalformedEventError(msg)
    return value


def _object(payload: bytes) -> dict[str, object]:
    data = json.loads(payload.decode("utf-8"))
    if not isinstance(data, dict):
        msg = "event is not an object"
        raise MalformedEventError(msg)
    return data


def _event(data: dict[str, object]) -> ShimEvent:
    argv = _typed(data, "argv", list)
    requirements = _typed(data, "requirements", list)
    return ShimEvent(
        tool=_typed(data, "tool", str),
        argv=tuple(_typed({"a": a}, "a", str) for a in argv),
        requirements=tuple(decode_requirement(r) for r in requirements),
        outcome=InstallOutcome(_typed(data, "outcome", str)),
        exit_code=_typed(data, "exit_code", int),
    )


def decode_event(payload: bytes) -> ShimEvent:
    """Decode one event, raising ``MalformedEventError`` for anything else."""
    if len(payload) > MAX_EVENT_BYTES:
        msg = f"oversized event ({len(payload)} bytes)"
        raise MalformedEventError(msg)
    try:
        return _event(_object(payload))
    except MalformedEventError:
        raise
    except UNTRUSTED_PARSE_ERRORS as exc:
        msg = f"undecodable event ({type(exc).__name__})"
        raise MalformedEventError(msg) from None
