"""R2: resolver mode end to end with a fake resolver, plus the runner, policy and merge rules."""

import sys
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from check_world import ECOSYSTEMS, REQUIREMENTS, check_service, fake_open_check_service
from guard_world import guard_sources
from sg_support import NOW

import slopguard.bootstrap.cli as composition
from slopguard.adapters.config.policy_yaml import dump_policy, load_policy, parse_policy
from slopguard.adapters.memory.fakes import FixedClock
from slopguard.adapters.resolvers.process import SubprocessRunner
from slopguard.application.check import CheckService, Resolved, collect
from slopguard.application.install import SOURCE_NOTICE, InstallResolution, merge
from slopguard.bootstrap import resolving
from slopguard.bootstrap.guard import build_guard
from slopguard.domain.ecosystem import PyPIEcosystem
from slopguard.domain.package import PackageRef, Requirement, Source, VersionSpec
from slopguard.domain.policy import ResolverModes
from slopguard.domain.risk import Decision
from slopguard.interfaces import cli
from slopguard.ports.parsing import InstallRequest, IssueKind, ManifestParser, ParseIssue
from slopguard.ports.report import FindingKind, Location
from slopguard.ports.resolving import Resolution, ResolutionStatus, ResolvedPackage, Unresolved

PY = PyPIEcosystem()


def pinned(name: str, version: str = "1.0") -> ResolvedPackage:
    return ResolvedPackage(PackageRef(PY.name(name), VersionSpec(f"=={version}"), Source.RESOLVER))


class FakeResolver:
    """Answers every request with a fixed resolution and remembers what it was asked."""

    def __init__(self, resolution: Resolution, tools: frozenset[str] = frozenset({"pip"})) -> None:
        self.resolution = resolution
        self.asked: list[Sequence[Requirement]] = []
        self._tools = tools

    @property
    def tools(self) -> frozenset[str]:
        return self._tools

    def resolve(self, request: InstallRequest, requirements: Sequence[Requirement]) -> Resolution:
        del request
        self.asked.append(requirements)
        return self.resolution


@pytest.fixture
def wrapper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Set up a project over the fake registry world; return the installer calls made."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(composition, "open_check_service", fake_open_check_service)
    ran: list[list[str]] = []

    def record(argv: Sequence[str]) -> int:
        ran.append(list(argv))
        return 0

    monkeypatch.setattr(cli, "run_real_installer", record)
    return ran


def use(monkeypatch: pytest.MonkeyPatch, resolver: FakeResolver) -> None:
    monkeypatch.setattr(resolving, "install_resolution", lambda _p: InstallResolution([resolver]))


def resolved(*packages: ResolvedPackage, unresolved: tuple[Unresolved, ...] = ()) -> Resolution:
    return Resolution(ResolutionStatus.RESOLVED, "pip", packages, unresolved)


def test_a_blocked_dependency_stops_the_install(
    wrapper: list[list[str]], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    use(monkeypatch, FakeResolver(resolved(pinned("requests"), pinned("evil-pkg"))))
    assert cli.main(["pip", "install", "requests"]) == cli.BLOCK
    assert wrapper == []
    err = capsys.readouterr().err
    assert "evil-pkg" in err
    assert "dependency (resolved by pip)" in err


def test_clean_dependencies_let_the_install_run(
    wrapper: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    resolver = FakeResolver(resolved(pinned("requests"), pinned("numpy")))
    use(monkeypatch, resolver)
    assert cli.main(["pip", "install", "requests"]) == 0
    assert wrapper == [["pip", "install", "requests"]]
    assert [r.name.value for r in resolver.asked[0] if r.name] == ["requests"]


def test_unresolved_requirements_block_by_default(
    wrapper: list[list[str]], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    named = PackageRef(PY.name("requests"), None, Source.INSTALL_COMMAND)
    use(monkeypatch, FakeResolver(resolved(unresolved=(Unresolved(named, "no wheel"),))))
    assert cli.main(["pip", "install", "requests"]) == cli.BLOCK
    assert wrapper == []
    assert "no wheel" in capsys.readouterr().err


def test_policy_can_make_dependencies_and_unresolved_items_warn(
    wrapper: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    @asynccontextmanager
    async def lenient(*_: object) -> AsyncIterator[CheckService]:
        policy = load_policy(None, ECOSYSTEMS)
        guard = build_guard(guard_sources(), policy, ECOSYSTEMS, FixedClock(NOW))
        yield CheckService(guard, ResolverModes(Decision.WARN, Decision.WARN))

    monkeypatch.setattr(composition, "open_check_service", lenient)
    named = PackageRef(PY.name("numpy"), None, Source.INSTALL_COMMAND)
    left = (Unresolved(named, "no wheel"),)
    use(
        monkeypatch, FakeResolver(resolved(pinned("requests"), pinned("evil-pkg"), unresolved=left))
    )
    assert cli.main(["pip", "install", "requests"]) == 0
    assert cli.main(["--strict", "pip", "install", "requests"]) == 2
    assert wrapper == [["pip", "install", "requests"]]


def test_skipped_resolution_says_so_and_falls_back_to_parse_only(
    wrapper: list[list[str]], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    skipped = Resolution(ResolutionStatus.SKIPPED, "pip", notice="pip is not on PATH")
    use(monkeypatch, FakeResolver(skipped))
    assert cli.main(["pip", "install", "requests"]) == 0
    assert "resolver mode skipped (pip is not on PATH)" in capsys.readouterr().err
    assert cli.main(["--offline", "pip", "install", "requests"]) == 0
    assert "resolver mode skipped (--offline)" in capsys.readouterr().err
    assert len(wrapper) == 2


def test_parse_only_and_unchecked_commands_never_run_the_resolver(
    wrapper: list[list[str]], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    resolver = FakeResolver(resolved())
    use(monkeypatch, resolver)
    assert cli.main([cli.PARSE_ONLY, "pip", "install", "requests"]) == 0
    assert "resolver mode" not in capsys.readouterr().err
    assert cli.main(["uv", "--directory", "elsewhere", "pip", "install", "x"]) != 0
    assert resolver.asked == []
    assert wrapper == [["pip", "install", "requests"]]


def test_a_custom_index_skips_resolution(
    wrapper: list[list[str]], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    resolver = FakeResolver(resolved())
    use(monkeypatch, resolver)
    argv = ["pip", "install", "--index-url", "https://pypi.example.invalid/simple", "requests"]
    assert cli.main(argv) == 0
    assert cli.main(["--strict", *argv]) == cli.BLOCK
    assert resolver.asked == []
    assert SOURCE_NOTICE in capsys.readouterr().err
    assert len(wrapper) == 1


def test_merge_marks_only_unnamed_packages_as_dependencies() -> None:
    named = PackageRef(PY.name("requests"), None, Source.INSTALL_COMMAND)
    issue = ParseIssue("resolver", "pip would download from mirror.example", IssueKind.SOURCE)
    resolution = Resolution(
        ResolutionStatus.RESOLVED, "pip", (pinned("requests"), pinned("idna")), (), (issue,)
    )
    result = merge({named: [Location("command line")]}, resolution)
    assert [n.value for n in result.transitive] == ["idna"]
    assert result.issues == (issue,)
    assert result.resolved == ("idna ==1.0", "requests ==1.0")
    assert InstallResolution([]).resolve(InstallRequest("yarn", PY.id, (), (), ()), {}, []).notice


async def test_check_service_caps_dependencies_and_reports_unresolved_items() -> None:
    files = {"requirements.txt": REQUIREMENTS}
    collected = collect(files, check_world_parsers())
    evil = PY.name("evil-pkg")
    numpy = next(r for r in collected.by_requirement if r.name == PY.name("numpy"))
    found = Resolved(frozenset({evil}), (Unresolved(numpy, "no wheel"),))
    service = CheckService(check_service()._assessor, ResolverModes(Decision.WARN, Decision.WARN))
    report = await service.check(collected.by_requirement, resolved=found)
    by_kind = {(f.name, f.kind): f for f in report.findings}
    assert by_kind["evil-pkg", FindingKind.MALICIOUS].decision is Decision.WARN
    assert "resolver.on_transitive" in by_kind["evil-pkg", FindingKind.MALICIOUS].reasons[-1]
    assert by_kind["numpy", FindingKind.UNRESOLVED].decision is Decision.WARN
    assert by_kind["numpy", FindingKind.UNRESOLVED].locations[0].path == "requirements.txt"


def check_world_parsers() -> "Sequence[ManifestParser]":
    from check_world import PARSERS  # noqa: PLC0415

    return PARSERS


def test_policy_files_carry_the_resolver_modes() -> None:
    text = "version: 1\nweights: {typosquat: 1.0}\nthresholds: {warn: 0.3, block: 0.6}\n"
    assert parse_policy(text, ECOSYSTEMS).resolver == ResolverModes()
    lenient = text + "resolver: {on_transitive: warn, on_unresolved: allow}\n"
    policy = parse_policy(lenient, ECOSYSTEMS)
    assert policy.resolver == ResolverModes(Decision.WARN, Decision.ALLOW)
    assert parse_policy(dump_policy(policy), ECOSYSTEMS).resolver == policy.resolver
    assert load_policy(None, ECOSYSTEMS).resolver == ResolverModes()


def test_the_runner_never_uses_a_shell_and_caps_output(tmp_path: Path) -> None:
    runner = SubprocessRunner(timeout_s=30, max_output=64)
    python = sys.executable
    assert runner.which("definitely-not-a-program-xyz") is None
    assert runner.run(["npm.cmd", "install"], tmp_path).returncode == 127
    assert runner.run([str(tmp_path / "x.bat")], tmp_path).returncode == 127
    echoed = runner.run(
        [python, "-c", "import sys; print(sys.stdin.read().upper())"], tmp_path, "hi"
    )
    assert echoed.stdout.strip() == "HI"
    assert not echoed.truncated
    big = runner.run([python, "-c", "print('x' * 1000)"], tmp_path)
    assert big.truncated
    assert len(big.stdout) == 64
    missing = runner.run([str(tmp_path / "missing-program")], tmp_path)
    assert missing.returncode == 126


def test_the_runner_stops_a_command_that_hangs(tmp_path: Path) -> None:
    runner = SubprocessRunner(timeout_s=0.5)
    result = runner.run([sys.executable, "-c", "import time; time.sleep(30)"], tmp_path)
    assert result.timed_out
