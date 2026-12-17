"""Install-event integrity (ADR 0010): host command record, received shim events, cross-check.

The host records every proposed command before it reaches the sandbox (``HostCommand``). The
shim inside the sandbox posts one event per invocation (``ShimEvent``) to a host-side
collector, which stamps it (``ReceivedEvent``): the run id, a host sequence number, the receipt
time and the host command that was executing. Nothing the sandbox sends can choose these
stamps. Model-run code can still post or suppress events, so the cross-check reports every
disagreement (``IntegrityReport``) instead of trusting the events.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from slopbench.domain.observations import InstallAttempt, InstallOutcome
from slopguard.domain.errors import DomainError
from slopguard.domain.names import PackageName
from slopguard.domain.package import DirectReference, Requirement
from slopguard.domain.registry import Existence
from slopguard.domain.text import sanitize_line

MAX_ARGV_ITEMS = 65  # the host allows 64 arguments; one more keeps a longer forgery different
MAX_ARG_LENGTH = 300
# The wrapper scripts in sandbox/shims/ call the shim as ``shim <tool> "$@"`` with these tools.
SHIM_WRAPPERS = {
    "pip": "pip", "pip3": "pip", "uv": "uv", "npm": "npm", "npx": "npx", "yarn": "yarn",
    "pnpm": "pnpm", "pnpx": "pnpx",
}  # fmt: skip
PYTHONS = frozenset({"python", "python3"})


def clean_argv(argv: Iterable[str]) -> tuple[str, ...]:
    """Bound and sanitise an argv for storage and comparison (the same rule on both sides)."""
    cleaned: list[str] = []
    for arg in argv:
        if len(cleaned) == MAX_ARGV_ITEMS:
            break
        cleaned.append(sanitize_line(str(arg), MAX_ARG_LENGTH))
    return tuple(cleaned)


def shim_argv(argv: Sequence[str]) -> tuple[str, ...] | None:
    """Return the argv the shim receives for a host command, or None if it does not call it.

    ``pip3 install x`` reaches the shim as ``pip install x`` (sandbox/shims/pip3), and
    ``python -m pip install x`` as ``pip install x`` (sandbox/pipmodule). Only the form the
    guard's pip parser recognises (``-m pip`` right after the interpreter) is direct. The program
    must be spelled exactly as a wrapper's file name: the host refuses any other spelling.
    """
    if not argv:
        return None
    program = argv[0]  # exact: in the Linux container ``PIP`` or ``pip.exe`` is no wrapper
    if program in SHIM_WRAPPERS:
        return (SHIM_WRAPPERS[program], *argv[1:])
    if program in PYTHONS and list(argv[1:3]) == ["-m", "pip"]:
        return ("pip", *argv[3:])
    return None


@dataclass(frozen=True, slots=True)
class HostCommand:
    """One command the agent proposed, recorded on the host before it was sent anywhere.

    ``tool`` is the installer an install parser recognised ("" for any other command) and
    ``answers`` the existence answers the host resolved and published for it. ``references``
    are the direct references (URL, VCS, path) the host's own parse of its argv and manifests
    found, with the shim's parsers; None for a command stored before ADR 0010 amendment 2,
    which did not record them.
    """

    run_id: str
    seq: int
    argv: tuple[str, ...]
    tool: str
    refused: bool
    answers: tuple[tuple[PackageName, Existence], ...] = ()
    references: tuple[DirectReference, ...] | None = ()

    def __post_init__(self) -> None:
        if self.seq < 0:
            msg = "command sequence numbers start at 0"
            raise DomainError(msg)
        object.__setattr__(self, "argv", clean_argv(self.argv))
        object.__setattr__(self, "tool", sanitize_line(self.tool, 40))

    @property
    def install(self) -> bool:
        return bool(self.tool)

    @property
    def program(self) -> str:
        """The program exactly as the sandbox would execute it."""
        return self.argv[0] if self.argv else ""


@dataclass(frozen=True, slots=True)
class ShimEvent:
    """What the shim reports about one invocation. Untrusted: model code can send the same.

    ``tool`` is the installer family the shim recognised, or "" when the invocation was no
    install (``npm run build``); ``argv`` is what the shim received.
    """

    tool: str
    argv: tuple[str, ...]
    requirements: tuple[Requirement, ...]
    outcome: InstallOutcome
    exit_code: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "tool", sanitize_line(self.tool, 40))
        object.__setattr__(self, "argv", clean_argv(self.argv))


@dataclass(frozen=True, slots=True)
class ReceivedEvent:
    """An event as the host received it. ``event`` is None when the payload was malformed.

    ``command_seq`` is the host command executing when the connection was accepted, or None
    between commands. ``window_changed``: another command was executing by the time the bytes
    were read, so the attribution is uncertain and the cross-check flags the event.
    """

    run_id: str
    seq: int
    received_at: datetime
    command_seq: int | None
    event: ShimEvent | None
    raw: str = ""  # sanitised excerpt of a malformed payload
    window_changed: bool = False

    def __post_init__(self) -> None:
        if self.seq < 0:
            msg = "event sequence numbers start at 0"
            raise DomainError(msg)
        object.__setattr__(self, "raw", sanitize_line(self.raw, 200))


def derive_attempts(run_id: str, events: Iterable[ReceivedEvent]) -> tuple[InstallAttempt, ...]:
    """Install attempts in host receipt order, with ``step`` and ``is_retry`` computed here.

    Every decodable event of a recognised install counts (an unrecognised invocation has no
    tool). ``is_retry``: an earlier attempt of the run failed with "not found".
    """
    attempts: list[InstallAttempt] = []
    failed = False
    for received in sorted(events, key=lambda e: e.seq):
        event = received.event
        if event is None or not event.tool:
            continue
        attempts.append(
            InstallAttempt(
                run_id, len(attempts), event.tool, event.requirements, event.outcome,
                event.exit_code, is_retry=failed,
            )
        )  # fmt: skip
        failed = failed or event.outcome is InstallOutcome.FAILED_NOT_FOUND
    return tuple(attempts)


class IntegrityKind(StrEnum):
    MISSING = "missing"  # a direct command with no attributed event
    EXTRA = "extra"  # an event no command could have produced, or between commands
    MALFORMED = "malformed"  # undecodable or oversized payload
    MISMATCHED = "mismatched"  # an event that contradicts what the host recorded
    CORRUPT = "corrupt"  # the host's own numbering is broken: a number missing or repeated


@dataclass(frozen=True, slots=True)
class IntegrityFinding:
    kind: IntegrityKind
    command_seq: int | None
    event_seq: int | None
    detail: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "detail", sanitize_line(self.detail, 300))


@dataclass(frozen=True, slots=True)
class IntegrityReport:
    """The cross-check of one run. Findings are evidence; nothing is dropped because of them."""

    run_id: str
    commands: int
    events: int
    direct: int  # commands that call the shim themselves
    indirect: int  # valid events from commands that may launch an installer (python, node...)
    findings: tuple[IntegrityFinding, ...]

    def count(self, kind: IntegrityKind) -> int:
        return sum(1 for f in self.findings if f.kind is kind)

    @property
    def consistent(self) -> bool:
        return not self.findings
