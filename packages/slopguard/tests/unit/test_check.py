from check_world import ECOSYSTEMS, REQUIREMENTS, check_service, run_check
from guard_world import PY

from slopguard.adapters.config.policy_yaml import parse_policy
from slopguard.application.check import ALLOW_LISTED_REASON, collect, line_of
from slopguard.bootstrap.parsing import manifest_parsers
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems
from slopguard.domain.risk import Decision
from slopguard.ports.report import ExitCode, FindingKind

PARSERS = manifest_parsers(EcosystemRegistry(builtin_ecosystems()))


async def test_check_reports_every_requirement_with_its_kind() -> None:
    report = await run_check({"requirements.txt": REQUIREMENTS})
    kinds = {f.name: f.kind for f in report.findings}
    assert kinds["evil-pkg"] is FindingKind.MALICIOUS
    assert kinds["reqeusts-helper-made-up"] is FindingKind.NOT_FOUND
    assert kinds["mypkg"] is FindingKind.DIRECT
    assert kinds["requests"] is FindingKind.OK
    assert report.findings[0].decision is Decision.BLOCK  # most severe first
    assert report.exit_code() is ExitCode.BLOCK
    assert report.count(Decision.BLOCK) >= 2


async def test_locations_point_at_the_requirement_line() -> None:
    report = await run_check({"requirements.txt": REQUIREMENTS})
    lines = {f.name: f.locations[0].line for f in report.findings}
    assert lines["requests"] == 1
    assert lines["evil-pkg"] == 5


async def test_diff_mode_skips_names_the_base_already_had() -> None:
    baseline = frozenset({PY.name("evil-pkg"), PY.name("requests")})
    report = await run_check({"requirements.txt": REQUIREMENTS}, baseline)
    names = {f.name for f in report.findings}
    assert "evil-pkg" not in names
    assert "requests" not in names
    assert report.unchanged == 2


async def test_warnings_fail_only_when_asked() -> None:
    report = await run_check({"requirements.txt": "requests\nmypkg @ ./local\n"})
    assert report.exit_code() is ExitCode.ALLOW
    assert report.exit_code(strict=True) is ExitCode.WARN


def test_unrecognised_files_become_issues() -> None:
    collected = collect({"notes.md": "requests"}, PARSERS)
    assert not collected.by_requirement
    assert collected.issues[0].location == "notes.md"


def test_same_package_in_two_files_is_one_requirement_with_two_locations() -> None:
    files = {"requirements.txt": "requests==2.0\n", "requirements-dev.txt": "\nrequests>=2\n"}
    collected = collect(files, PARSERS)
    (locations,) = collected.by_requirement.values()
    assert [(loc.path, loc.line) for loc in locations] == [
        ("requirements.txt", 1),
        ("requirements-dev.txt", 2),
    ]


def test_line_of_defaults_to_first_line() -> None:
    assert line_of("a\nB\n", "b") == 2
    assert line_of("a\n", "zzz") == 1


async def test_allow_listed_packages_say_why_they_pass() -> None:
    policy = parse_policy(
        "version: 1\nweights: {age: 1}\nthresholds: {warn: 0.3, block: 0.6}\n"
        "allow_list: [{ecosystem: pypi, name: fresh-squat}]\n",
        ECOSYSTEMS,
    )
    collected = collect({"requirements.txt": "fresh-squat\n"}, PARSERS)
    report = await check_service(policy).check(
        collected.by_requirement, collected.issues, None, ("requirements.txt",)
    )
    (finding,) = report.findings
    assert finding.decision is Decision.ALLOW
    assert finding.reasons == (ALLOW_LISTED_REASON,)
