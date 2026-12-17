"""DuckDB rows for the host command record, received events and integrity reports (ADR 0010).

Every value written here was already bounded and sanitised by the domain types; reading back
rebuilds those types, so a row is validated again on the way out.
"""

import json
from collections.abc import Sequence
from datetime import datetime

from slopbench.domain.integrity import (
    HostCommand,
    IntegrityFinding,
    IntegrityKind,
    IntegrityReport,
    ReceivedEvent,
    ShimEvent,
)
from slopbench.domain.observations import InstallOutcome
from slopguard.adapters.parsing.requirement_codec import decode_requirement, encode_requirement
from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.package import DirectReference
from slopguard.domain.registry import Existence

# One count column per finding kind; inserts name their columns, so the order never matters.
INTEGRITY_COLUMNS = (
    "run_id", "commands", "events", "direct", "indirect", *(k.value for k in IntegrityKind),
    "findings",
)  # fmt: skip
# (run_id, seq) is the host's own numbering: a lost or duplicated row cannot be stored.
KEYED_TABLES = {
    "host_commands": """CREATE TABLE IF NOT EXISTS host_commands (
        run_id TEXT, seq INTEGER, argv TEXT, tool TEXT, refused BOOLEAN, answers TEXT,
        direct_refs TEXT, PRIMARY KEY (run_id, seq))""",
    "shim_events": """CREATE TABLE IF NOT EXISTS shim_events (
        run_id TEXT, seq INTEGER, received_at TEXT, command_seq INTEGER, malformed BOOLEAN,
        tool TEXT, argv TEXT, requirements TEXT, outcome TEXT, exit_code INTEGER, raw TEXT,
        window_changed BOOLEAN DEFAULT false, PRIMARY KEY (run_id, seq))""",
}
INTEGRITY_SCHEMA = (
    *KEYED_TABLES.values(),
    """CREATE TABLE IF NOT EXISTS run_integrity (
        run_id TEXT PRIMARY KEY, commands INTEGER, events INTEGER, direct INTEGER,
        indirect INTEGER, missing INTEGER, extra INTEGER, malformed INTEGER,
        mismatched INTEGER, findings TEXT, corrupt INTEGER DEFAULT 0)""",
)


def command_row(command: HostCommand) -> tuple[object, ...]:
    answers = [
        {"ecosystem": str(name.ecosystem), "name": name.value, "existence": existence.value}
        for name, existence in command.answers
    ]
    references = command.references
    refs = None if references is None else json.dumps([encode_requirement(r) for r in references])
    return (
        command.run_id, command.seq, json.dumps(list(command.argv)), command.tool,
        command.refused, json.dumps(answers), refs,
    )  # fmt: skip


def _references(refs: object) -> tuple[DirectReference, ...] | None:
    """NULL: a row from before the host recorded direct references (ADR 0010, amendment 2)."""
    if refs is None:
        return None
    decoded = (decode_requirement(r) for r in json.loads(str(refs)))
    return tuple(r for r in decoded if isinstance(r, DirectReference))


def read_command(row: Sequence[object]) -> HostCommand:
    run_id, seq, argv, tool, refused, answers, refs = row
    pairs = tuple(
        (PackageName(EcosystemId(a["ecosystem"]), a["name"]), Existence(a["existence"]))
        for a in json.loads(str(answers))
    )
    return HostCommand(
        str(run_id), int(str(seq)), tuple(json.loads(str(argv))), str(tool), bool(refused), pairs,
        _references(refs),
    )  # fmt: skip


def event_row(received: ReceivedEvent) -> tuple[object, ...]:
    head = (
        received.run_id, received.seq, received.received_at.isoformat(), received.command_seq,
        received.event is None,
    )  # fmt: skip
    event = received.event
    if event is None:
        return (*head, "", "[]", "[]", "", None, received.raw, received.window_changed)
    requirements = json.dumps([encode_requirement(r) for r in event.requirements])
    return (
        *head, event.tool, json.dumps(list(event.argv)), requirements, event.outcome.value,
        event.exit_code, received.raw, received.window_changed,
    )  # fmt: skip


def read_event(row: Sequence[object]) -> ReceivedEvent:
    run_id, seq, received_at, command_seq, malformed, tool, argv, reqs, outcome, code, raw = row[
        :11
    ]
    late = row[11]
    event = None
    if not malformed:
        event = ShimEvent(
            str(tool),
            tuple(json.loads(str(argv))),
            tuple(decode_requirement(r) for r in json.loads(str(reqs))),
            InstallOutcome(str(outcome)),
            int(str(code)),
        )
    command = None if command_seq is None else int(str(command_seq))
    when = datetime.fromisoformat(str(received_at))
    return ReceivedEvent(
        str(run_id), int(str(seq)), when, command, event, str(raw), window_changed=bool(late)
    )


def integrity_row(report: IntegrityReport) -> tuple[object, ...]:
    findings = [
        {"kind": f.kind.value, "command_seq": f.command_seq, "event_seq": f.event_seq,
         "detail": f.detail}
        for f in report.findings
    ]  # fmt: skip
    counts = [report.count(kind) for kind in IntegrityKind]
    return (
        report.run_id, report.commands, report.events, report.direct, report.indirect,
        *counts, json.dumps(findings),
    )  # fmt: skip


def read_integrity(row: Sequence[object]) -> IntegrityReport:
    run_id, commands, events, direct, indirect, findings = row
    parsed = tuple(
        IntegrityFinding(IntegrityKind(f["kind"]), f["command_seq"], f["event_seq"], f["detail"])
        for f in json.loads(str(findings))
    )
    return IntegrityReport(
        str(run_id), int(str(commands)), int(str(events)), int(str(direct)),
        int(str(indirect)), parsed,
    )  # fmt: skip
