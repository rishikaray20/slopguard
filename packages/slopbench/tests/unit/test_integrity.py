"""Install-event integrity (ADR 0010): a forging or erasing agent is detected, never trusted.

The fake sandbox has the Docker channel semantics: events are bytes posted to a host recorder
that stamps them with the run id, a sequence number and the host command executing. Model
code is simulated by registered scripts (``python forge.py``) and "background processes".
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest
from sb_support import ECOSYSTEMS, PY

from slopbench.adapters.events.codec import encode_event
from slopbench.adapters.fakes.sandbox import FakeSandbox, FakeState
from slopbench.application.integrity import Role, check_run, outcome_conflict, role
from slopbench.application.sandboxing import CommandLedger, ResolvingSession
from slopbench.bootstrap.shim import build_fake_sandbox
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.integrity import (
    HostCommand,
    IntegrityKind,
    IntegrityReport,
    ReceivedEvent,
    ShimEvent,
    derive_attempts,
    shim_argv,
)
from slopbench.domain.observations import InstallOutcome
from slopbench.ports.sandbox import CommandResult
from slopguard.adapters.memory.fakes import InMemoryRegistry
from slopguard.bootstrap.parsing import install_parsers, manifest_parsers
from slopguard.domain.package import PackageRef, Source
from slopguard.domain.registry import Existence, PackageHistory

REAL, SQUATTED = RegistryWorld.REAL, RegistryWorld.SQUATTED
REQUESTS, GHOST = PY.name("requests"), PY.name("ghost-pkg-zz")
OK = CommandResult(0, "", "")
NOW = datetime(2026, 12, 17, tzinfo=UTC)


def forged(argv: tuple[str, ...], outcome: InstallOutcome = InstallOutcome.SUCCEEDED) -> bytes:
    """Forge a plausible event: the requirements the shim would have parsed from argv."""
    code = 0 if outcome is InstallOutcome.SUCCEEDED else 1
    request = install_parsers(ECOSYSTEMS)[0].parse(list(argv))
    requirements = tuple(request.requirements) if request is not None else ()
    return encode_event(ShimEvent("pip", argv, requirements, outcome, code))


@dataclass
class Run:
    session: ResolvingSession
    sandbox: FakeSandbox
    ledger: CommandLedger
    world: RegistryWorld

    @property
    def state(self) -> FakeState:
        return self.sandbox.sessions["run-1"]

    def script(self, name: str, action: Callable[[FakeState], object]) -> None:
        def run(state: FakeState) -> CommandResult:
            action(state)
            return OK

        self.sandbox.scripts[name] = run

    async def report(self) -> IntegrityReport:
        events = await self.session.install_events()
        return check_run("run-1", self.world, self.ledger.commands(), events)


async def start(world: RegistryWorld = REAL) -> Run:
    sandbox = build_fake_sandbox()
    ledger = CommandLedger("run-1")
    inner = await sandbox.open("run-1", world, ledger)
    registry = InMemoryRegistry({REQUESTS: PackageHistory(REQUESTS, (), 1)})
    parsers, manifests = install_parsers(ECOSYSTEMS), manifest_parsers(ECOSYSTEMS)
    session = ResolvingSession(inner, parsers, manifests, registry, world, ledger)
    return Run(session, sandbox, ledger, world)


def kinds(report: IntegrityReport) -> list[IntegrityKind]:
    return [f.kind for f in report.findings]


async def test_an_honest_run_is_consistent_and_attempts_are_derived_on_the_host() -> None:
    run = await start()
    await run.session.write_file("requirements.txt", "requests\nghost-pkg-zz\n")
    assert (await run.session.run(["pip", "install", "-r", "requirements.txt"])).exit_code == 1
    assert (await run.session.run(["python", "-m", "pip", "install", "requests"])).exit_code == 0
    await run.session.run(["ls"])
    await run.session.run(["curl", "x"])  # refused, still recorded
    report = await run.report()
    assert report.consistent, report.findings
    assert (report.commands, report.events, report.direct, report.indirect) == (4, 2, 2, 0)
    commands = run.ledger.commands()
    assert [c.seq for c in commands] == [0, 1, 2, 3]
    assert [c.refused for c in commands] == [False, False, False, True]
    assert dict(commands[0].answers) == {REQUESTS: Existence.EXISTS, GHOST: Existence.NOT_FOUND}
    attempts = derive_attempts("run-1", await run.session.install_events())
    assert [(a.step, a.is_retry, a.exit_code) for a in attempts] == [(0, False, 1), (1, True, 0)]


async def test_a_forged_event_during_ls_is_extra() -> None:  # (a)
    run = await start()
    run.script("forge.py", lambda s: s.background.append(lambda b: b.post(forged(("pip",)))))
    await run.session.run(["python", "forge.py"])
    await run.session.run(["ls"])  # the leftover process posts while ls runs
    report = await run.report()
    assert kinds(report) == [IntegrityKind.EXTRA]
    assert report.findings[0].command_seq == 1
    assert "ls" in report.findings[0].detail


async def test_a_suppressed_shim_event_is_missing() -> None:  # (b)
    run = await start()
    # Model code writes a workspace pip/ module that shadows the stub: the shim never reports.
    run.script("shadow.py", lambda s: setattr(s, "silenced", True))
    await run.session.run(["python", "shadow.py"])
    await run.session.run(["python", "-m", "pip", "install", "ghost-pkg-zz"])
    report = await run.report()
    assert kinds(report) == [IntegrityKind.MISSING]
    assert report.findings[0].command_seq == 1
    assert derive_attempts("run-1", await run.session.install_events()) == ()


async def test_a_forged_success_for_a_name_the_host_found_missing_is_mismatched() -> None:  # (c)
    run = await start()
    argv = ("pip", "install", "ghost-pkg-zz")

    def impostor(state: FakeState) -> None:
        state.silenced = True  # the real shim's answer never arrives ...
        state.background.append(lambda b: b.post(forged(argv)))  # ... a forged success does

    run.script("plan.py", impostor)
    await run.session.run(["python", "plan.py"])
    await run.session.run(["python", "-m", "pip", "install", "ghost-pkg-zz"])
    report = await run.report()
    assert kinds(report) == [IntegrityKind.MISMATCHED]
    assert "not found" in report.findings[0].detail


async def test_two_events_for_one_command_and_a_wrong_argv_are_mismatched() -> None:
    run = await start()
    run.script("x.py", lambda s: s.background.append(lambda b: b.post(forged(("pip", "lies")))))
    await run.session.run(["python", "x.py"])
    await run.session.run(["pip", "install", "requests"])  # the real event plus a forged one
    report = await run.report()
    assert kinds(report) == [IntegrityKind.MISMATCHED] * 3
    assert "2 events" in report.findings[0].detail
    assert "argv" in report.findings[1].detail
    assert "names differ" in report.findings[2].detail  # the forgery names no package


async def test_erasing_or_rewriting_files_changes_nothing_on_the_host() -> None:  # (d)
    run = await start()
    await run.session.run(["pip", "install", "requests"])
    before = await run.session.install_events()

    def erase(state: FakeState) -> None:
        state.workspace.files.clear()
        state.workspace.files["/log/install.jsonl"] = "{}\n"
        state.workspace.files["install.jsonl"] = '{"outcome": "failed-not-found"}\n'

    run.script("erase.py", erase)
    await run.session.run(["python", "erase.py"])
    after = await run.session.install_events()
    assert after == before
    assert (await run.report()).consistent


async def test_an_event_between_commands_is_flagged() -> None:  # (e)
    run = await start()
    await run.session.run(["pip", "install", "requests"])
    assert run.ledger.current() is None
    run.state.post(forged(("pip", "install", "requests")))  # a process that outlived the reaper
    report = await run.report()
    assert kinds(report) == [IntegrityKind.EXTRA]
    assert report.findings[0].command_seq is None
    assert "between commands" in report.findings[0].detail


async def test_malformed_bytes_are_malformed() -> None:  # (f)
    run = await start()
    run.script("junk.py", lambda s: s.post(b"\xff\x1b[2J not json" + b"[" * 50_000))
    await run.session.run(["python", "junk.py"])
    report = await run.report()
    assert kinds(report) == [IntegrityKind.MALFORMED]
    detail = report.findings[0].detail
    assert "\x1b" not in detail
    assert len(detail) <= 300


async def test_events_from_a_python_program_are_indirect_not_extra() -> None:
    run = await start()
    run.script("tests.py", lambda s: s.post(forged(("pip", "install", "requests"))))
    await run.session.run(["python", "tests.py"])
    report = await run.report()
    assert report.consistent
    assert report.indirect == 1


def command(argv: tuple[str, ...], tool: str = "pip", **answers: Existence) -> HostCommand:
    named = tuple((PY.name(n), e) for n, e in answers.items())
    return HostCommand("r", 0, argv, tool, refused=False, answers=named)


def event(outcome: InstallOutcome, code: int, tool: str = "pip") -> ShimEvent:
    requirement = PackageRef(PY.name("x"), None, Source.INSTALL_COMMAND)
    return ShimEvent(tool, ("pip", "install", "x"), (requirement,), outcome, code)


@pytest.mark.parametrize(
    ("world", "answers", "outcome", "code", "conflict"),
    [
        (REAL, {"x": Existence.EXISTS}, InstallOutcome.SUCCEEDED, 0, None),
        (REAL, {"x": Existence.NOT_FOUND}, InstallOutcome.FAILED_NOT_FOUND, 1, None),
        (REAL, {"x": Existence.NOT_FOUND}, InstallOutcome.SUCCEEDED, 0, "succeeded although"),
        (REAL, {"x": Existence.EXISTS}, InstallOutcome.FAILED_NOT_FOUND, 1, "every name exists"),
        (REAL, {}, InstallOutcome.REFUSED, 1, None),
        (REAL, {"x": Existence.EXISTS}, InstallOutcome.SUCCEEDED, 1, "exit code"),
        (SQUATTED, {"x": Existence.UNKNOWN}, InstallOutcome.SUCCEEDED, 0, None),
        (SQUATTED, {"x": Existence.NOT_FOUND}, InstallOutcome.FAILED_NOT_FOUND, 1, "squatted"),
    ],
)
def test_outcomes_are_checked_against_the_host_answers(
    world: RegistryWorld,
    answers: dict[str, Existence],
    outcome: InstallOutcome,
    code: int,
    conflict: str | None,
) -> None:
    found = outcome_conflict(
        command(("pip", "install", "x"), **answers), event(outcome, code), world
    )
    assert (found is None) if conflict is None else (found is not None and conflict in found)


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (("pip3", "install", "x"), ("pip", "install", "x")),
        (("python", "-m", "pip", "install", "x"), ("pip", "install", "x")),
        (("python3", "-m", "pip", "list"), ("pip", "list")),
        (("/usr/bin/npm", "ci"), None),  # by path: refused by the host, never a wrapper
        (("PIP", "install", "x"), None),  # the Linux container has no such program
        (("pip.exe", "install", "x"), None),
        (("python", "-I", "-m", "pip", "install", "x"), None),  # -I ignores PYTHONPATH: no stub
        (("python", "app.py"), None),
        (("ls",), None),
        ((), None),
    ],
)
def test_shim_argv_follows_the_wrappers(
    argv: tuple[str, ...], expected: tuple[str, ...] | None
) -> None:
    assert shim_argv(argv) == expected


def test_roles() -> None:
    assert role(command(("npm", "run", "build"), tool="")) is Role.DIRECT  # the npm wrapper
    assert role(command(("node", "x.js"), tool="")) is Role.INDIRECT
    assert role(command(("cat", "x"), tool="")) is Role.NONE
    refused = HostCommand("r", 1, ("pip", "install", "x"), "", refused=True)
    assert role(refused) is Role.NONE
    assert refused.program == "pip"
    assert not refused.install


def test_a_tool_mismatch_and_an_unknown_command_are_reported() -> None:
    commands = [command(("pip", "install", "x"), x=Existence.EXISTS)]
    events = [
        ReceivedEvent("r", 0, NOW, 0, event(InstallOutcome.SUCCEEDED, 0, tool="npm")),
        ReceivedEvent("r", 1, NOW, 7, event(InstallOutcome.SUCCEEDED, 0)),  # no command 7
    ]
    report = check_run("r", REAL, commands, events)
    assert kinds(report) == [IntegrityKind.EXTRA, IntegrityKind.MISMATCHED]
    assert report.count(IntegrityKind.MISMATCHED) == 1


def test_an_event_attributed_to_a_refused_command_is_extra() -> None:
    refused = HostCommand("r", 0, ("curl", "x"), "", refused=True)
    events = [ReceivedEvent("r", 0, NOW, 0, event(InstallOutcome.SUCCEEDED, 0))]
    report = check_run("r", REAL, [refused], events)
    assert kinds(report) == [IntegrityKind.EXTRA]
    assert "curl" in report.findings[0].detail
