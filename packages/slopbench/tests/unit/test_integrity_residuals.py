"""ADR 0010 amendment 2: residuals an independent re-check of amendment 1 found.

Every ``test_residual_*`` test failed before its fix. The residuals: a corrupt-numbering detail
left out numbers beyond the range (2a); with a repeated command number the report depended on
the order of the rows (2b).
"""

from dataclasses import replace
from datetime import UTC, datetime

from sb_support import PY

from slopbench.application.integrity import check_run
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.integrity import HostCommand, IntegrityKind, ReceivedEvent, ShimEvent
from slopbench.domain.observations import InstallOutcome
from slopguard.domain.package import PackageRef, Source
from slopguard.domain.registry import Existence

NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)
REAL = RegistryWorld.REAL


def kinds(report: object) -> list[IntegrityKind]:
    return [f.kind for f in report.findings]  # type: ignore[attr-defined]


# Residual 2a: for command numbers [0, 100] the detail said only "missing [1]".


def test_residual_2a_numbers_beyond_the_range_are_listed() -> None:
    commands = [
        HostCommand("r", 0, ("ls",), "", refused=False),
        HostCommand("r", 100, ("ls",), "", refused=False),
    ]
    (finding,) = check_run("r", REAL, commands, []).findings
    assert finding.kind is IntegrityKind.CORRUPT
    assert "missing [1], repeated [], out of range [100]" in finding.detail


# Residual 2b: with a repeated command number the first row was checked, so [a, b] and [b, a]
# gave different reports.


def _repeated() -> tuple[list[HostCommand], list[ReceivedEvent]]:
    x = PackageRef(PY.name("x"), None, Source.INSTALL_COMMAND)
    pip = HostCommand(
        "r", 0, ("pip", "install", "x"), "pip", refused=False,
        answers=((PY.name("x"), Existence.EXISTS),),
    )  # fmt: skip
    ls = HostCommand("r", 0, ("ls",), "", refused=False)
    event = ShimEvent("pip", ("pip", "install", "x"), (x,), InstallOutcome.SUCCEEDED, 0)
    other = replace(event, exit_code=1, outcome=InstallOutcome.FAILED_NOT_FOUND)
    events = [ReceivedEvent("r", 0, NOW, 0, event), ReceivedEvent("r", 0, NOW, 0, other)]
    return [pip, ls], events


def test_residual_2b_repeated_numbers_give_the_same_report_in_any_order() -> None:
    commands, events = _repeated()
    forward = check_run("r", REAL, commands, events)
    backward = check_run("r", REAL, commands[::-1], events[::-1])
    assert forward == backward
    assert kinds(forward) == [IntegrityKind.CORRUPT] * 2 + [IntegrityKind.EXTRA] * 2
    assert forward.direct == 0  # neither command of the repeated number is checked
    extra = [f.detail for f in forward.findings if f.kind is IntegrityKind.EXTRA]
    assert all("recorded more than once" in d for d in extra)
