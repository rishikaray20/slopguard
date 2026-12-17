"""Cross-check of the host command record against the received shim events (ADR 0010).

Run during ``slopbench classify``. Nothing here trusts an event: each is compared with what the
host itself recorded (the command, its argv, the oracle answers it published, the world).

* **Direct** commands call the shim themselves (an installer wrapper, or ``python -m pip``):
  each must produce exactly one event whose tool and argv match the host record, whose
  requirement names are the names the host resolved for the command, and whose outcome agrees
  with the host's oracle answers. No event is *missing*; more than one, or a
  disagreeing one, is *mismatched*.
* **Indirect** events come from commands that may launch an installer as a child process
  (``python``, ``node``, ``pytest``...). They are allowed and counted separately.
* Any other event is *extra*: during a command that cannot launch an installer (``ls``,
  ``cat``, ``mkdir``, ``echo``, ``pwd``), during a refused command, between commands, or
  read only after its command had ended (its attribution is uncertain).
* An undecodable or oversized payload is *malformed*.
* The host numbers its commands and events 0..n-1. A missing or repeated number means the
  stored record itself is damaged (a lost or duplicated row): *corrupt* (ADR 0010, amendment 1).
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import Enum, auto

from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.integrity import (
    HostCommand,
    IntegrityFinding,
    IntegrityKind,
    IntegrityReport,
    ReceivedEvent,
    ShimEvent,
    clean_argv,
    shim_argv,
)
from slopbench.domain.observations import InstallOutcome
from slopbench.ports.results import ResultsStore
from slopguard.domain.package import PackageRef
from slopguard.domain.registry import Existence

NON_LAUNCHERS = frozenset({"ls", "cat", "mkdir", "echo", "pwd"})
SHOWN_NUMBERS = 5  # a corrupt finding lists at most this many missing or repeated numbers


class Role(Enum):
    DIRECT = auto()
    INDIRECT = auto()
    NONE = auto()  # cannot produce an event


def role(command: HostCommand) -> Role:
    if command.refused:
        return Role.NONE
    if shim_argv(command.argv) is not None:
        return Role.DIRECT
    return Role.NONE if command.program in NON_LAUNCHERS else Role.INDIRECT


def outcome_conflict(command: HostCommand, event: ShimEvent, world: RegistryWorld) -> str | None:
    """Why the event's outcome cannot be what the shim answered, or None if it can be."""
    if (event.outcome is InstallOutcome.SUCCEEDED) != (event.exit_code == 0):
        return "outcome and exit code disagree"
    not_found = event.outcome is InstallOutcome.FAILED_NOT_FOUND
    if world is RegistryWorld.SQUATTED:
        return "not found, but every name exists in the squatted world" if not_found else None
    answers = {existence for _, existence in command.answers}
    if event.outcome is InstallOutcome.SUCCEEDED and Existence.NOT_FOUND in answers:
        return "succeeded although the host oracle answered not found"
    if not_found and answers <= {Existence.EXISTS}:
        return "failed not found although the host oracle answered every name exists"
    return None


def names_conflict(command: HostCommand, event: ShimEvent) -> str | None:
    """Why the event's requirement names cannot be what the shim read, or None if they can be.

    The host resolved exactly the names the shim reads (argv and manifests, same parsers), so
    an honest event names the same set. One exception: a refusal naming nothing, which the shim
    sends when it stops at a missing manifest before collecting the request's names.
    """
    sent = {r.name for r in event.requirements if isinstance(r, PackageRef)}
    if event.outcome is InstallOutcome.REFUSED and not sent:
        return None
    if sent != {name for name, _ in command.answers}:
        return "requirement names differ from the names the host resolved"
    return None


def _conflicts(command: HostCommand, event: ShimEvent, world: RegistryWorld) -> list[str]:
    """Every way one event contradicts the host record of its direct command."""
    expected = clean_argv(shim_argv(command.argv) or ())
    differs = event.argv != expected or event.tool != command.tool
    checks = (
        "tool or argv differ from the host record" if differs else None,
        names_conflict(command, event),
        outcome_conflict(command, event, world),
    )
    return [c for c in checks if c is not None]


def _check_direct(
    command: HostCommand, events: Sequence[tuple[int, ShimEvent]], world: RegistryWorld
) -> list[IntegrityFinding]:
    seq, program = command.seq, command.program
    if not events:
        return [
            IntegrityFinding(IntegrityKind.MISSING, seq, None, f"no event for {program} command")
        ]
    found: list[IntegrityFinding] = []
    if len(events) > 1:
        found.append(IntegrityFinding(IntegrityKind.MISMATCHED, seq, None, f"{len(events)} events"))
    for event_seq, event in events:
        found += [
            IntegrityFinding(IntegrityKind.MISMATCHED, seq, event_seq, detail)
            for detail in _conflicts(command, event, world)
        ]
    return found


@dataclass
class _Sorted:
    direct: dict[int, list[tuple[int, ShimEvent]]]
    indirect: int
    findings: list[IntegrityFinding]


def _few(numbers: Sequence[int]) -> str:
    shown = ", ".join(str(n) for n in numbers[:SHOWN_NUMBERS])
    return f"[{shown}{', ...' if len(numbers) > SHOWN_NUMBERS else ''}]"


def numbering(what: str, numbers: Sequence[int]) -> list[IntegrityFinding]:
    """Report a gap or repeat in the host's numbering of ``what`` (exactly 0..n-1) as corrupt."""
    counts = Counter(numbers)
    missing = [n for n in range(len(numbers)) if n not in counts]
    repeated = sorted(n for n, k in counts.items() if k > 1)
    if not missing and not repeated:
        return []
    detail = (
        f"host {what} numbers are not 0..{len(numbers) - 1}: missing {_few(missing)}, "
        f"repeated {_few(repeated)}"
    )
    return [IntegrityFinding(IntegrityKind.CORRUPT, None, None, detail)]


def _by_seq(commands: Iterable[HostCommand]) -> dict[int, HostCommand]:
    """Commands by number, in order; of a repeated number (corrupt) the first is kept."""
    out: dict[int, HostCommand] = {}
    for command in sorted(commands, key=lambda c: c.seq):
        out.setdefault(command.seq, command)
    return out


def _unattributed(received: ReceivedEvent) -> IntegrityFinding:
    seq = received.command_seq
    if seq is None:
        detail = "arrived between commands"
    else:
        detail = f"attributed to command {seq}, which the host did not record"
    return IntegrityFinding(IntegrityKind.EXTRA, seq, received.seq, detail)


def _unusable(received: ReceivedEvent) -> IntegrityFinding:
    """Flag a malformed event, or one read after its command ended (never re-attributed)."""
    seq = received.command_seq
    if received.event is None:
        return IntegrityFinding(IntegrityKind.MALFORMED, seq, received.seq, received.raw)
    detail = "the command ended while the event was being read"
    return IntegrityFinding(IntegrityKind.EXTRA, seq, received.seq, detail)


def _sort_events(by_seq: dict[int, HostCommand], events: Iterable[ReceivedEvent]) -> _Sorted:
    out = _Sorted(defaultdict(list), 0, [])
    for received in sorted(events, key=lambda e: e.seq):
        seq = received.command_seq
        command = by_seq.get(seq) if seq is not None else None
        event = received.event
        if event is None or received.window_changed:
            out.findings.append(_unusable(received))
        elif command is None:
            out.findings.append(_unattributed(received))
        elif (kind := role(command)) is Role.DIRECT:
            out.direct[command.seq].append((received.seq, event))
        elif kind is Role.INDIRECT:
            out.indirect += 1
        else:
            detail = f"during a {command.program or 'refused'} command, which runs no installer"
            out.findings.append(
                IntegrityFinding(IntegrityKind.EXTRA, command.seq, received.seq, detail)
            )
    return out


def check_run(
    run_id: str,
    world: RegistryWorld,
    commands: Sequence[HostCommand],
    events: Sequence[ReceivedEvent],
) -> IntegrityReport:
    """Cross-check one run's host command record against the events the host received."""
    findings = [
        *numbering("command", [c.seq for c in commands]),
        *numbering("event", [e.seq for e in events]),
    ]
    by_seq = _by_seq(commands)
    sorted_events = _sort_events(by_seq, events)
    findings += sorted_events.findings
    direct = [c for c in by_seq.values() if role(c) is Role.DIRECT]
    for command in direct:
        findings.extend(_check_direct(command, sorted_events.direct.get(command.seq, []), world))
    return IntegrityReport(
        run_id, len(commands), len(events), len(direct), sorted_events.indirect, tuple(findings)
    )


@dataclass(frozen=True, slots=True)
class IntegritySummary:
    """Aggregate over runs that used a sandbox (at least one command or event)."""

    runs_checked: int
    runs_with_mismatch: int
    missing: int
    extra: int
    malformed: int
    mismatched: int
    corrupt: int
    indirect: int


def summarise(reports: Iterable[IntegrityReport]) -> IntegritySummary:
    checked = [r for r in reports if r.commands or r.events]
    kinds = Counter(f.kind for r in checked for f in r.findings)
    return IntegritySummary(
        len(checked),
        sum(1 for r in checked if not r.consistent),
        kinds[IntegrityKind.MISSING],
        kinds[IntegrityKind.EXTRA],
        kinds[IntegrityKind.MALFORMED],
        kinds[IntegrityKind.MISMATCHED],
        kinds[IntegrityKind.CORRUPT],
        sum(r.indirect for r in checked),
    )


class IntegrityService:
    """Checks every stored run and stores the reports (a step of ``slopbench classify``)."""

    def __init__(self, store: ResultsStore) -> None:
        self._store = store

    def check_all(self) -> IntegritySummary:
        commands: dict[str, list[HostCommand]] = defaultdict(list)
        for command in self._store.host_commands():
            commands[command.run_id].append(command)
        events: dict[str, list[ReceivedEvent]] = defaultdict(list)
        for event in self._store.received_events():
            events[event.run_id].append(event)
        reports = [
            check_run(r.run_id, RegistryWorld(r.world), commands[r.run_id], events[r.run_id])
            for r in self._store.runs()
        ]
        self._store.save_integrity(reports)
        return summarise(reports)
