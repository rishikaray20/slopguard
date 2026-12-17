import json
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from importlib.metadata import version
from pathlib import Path

import pytest
import respx
from check_world import REQUIREMENTS, fake_open_check_service
from sg_support import load_fixture

import slopguard
from slopguard.adapters.cache.sqlite_cache import connect
from slopguard.adapters.popularity.sources import NPM_SEARCH_URL, TOP_PYPI_URL
from slopguard.adapters.snapshot.npm_total import REPLICATE_DB_URL
from slopguard.adapters.snapshot.store import SqliteNameSnapshot
from slopguard.adapters.vcs.git import (
    GitLockfileHistory,
    git_show,
    names_at,
    revision_exists,
    valid_revision,
)
from slopguard.application.check import collect
from slopguard.bootstrap import cli as composition
from slopguard.bootstrap.cli import CliOptions, contact, data_dir, open_check_service, parsers
from slopguard.domain.names import NPM, PYPI, PackageName
from slopguard.domain.registry import SnapshotCompleteness
from slopguard.interfaces import cli


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(composition, "open_check_service", fake_open_check_service)
    (tmp_path / "requirements.txt").write_text(REQUIREMENTS, encoding="utf-8")
    return tmp_path


def test_check_text_blocks_and_exits_one(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert project.is_dir()
    assert cli.main(["check"]) == 1
    out = capsys.readouterr().out
    assert "BLOCK  pypi  evil-pkg" in out
    assert "ALLOW" not in out  # only with --verbose


def test_check_writes_sarif_to_a_file(project: Path) -> None:
    target = project / "out.sarif"
    assert (
        cli.main(["check", "requirements.txt", "--format", "sarif", "--output", str(target)]) == 1
    )
    assert json.loads(target.read_text("utf-8"))["version"] == "2.1.0"


def test_check_json_to_stdout(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert project.is_dir()
    cli.main(["check", "--format", "json"])
    assert json.loads(capsys.readouterr().out)["summary"]["blocked"] == 3


def test_usage_errors_exit_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert cli.main(["check"]) == cli.ERROR  # no manifest here
    assert cli.main(["check", "missing.txt"]) == cli.ERROR
    (tmp_path / "requirements.txt").write_text("requests\n", encoding="utf-8")
    assert cli.main(["check", "--diff=-p"]) == cli.ERROR
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["check", "--format", "xml"])
    assert exit_info.value.code == cli.ERROR  # argparse errors are 3, not 2
    assert "slopguard:" in capsys.readouterr().err


def test_strict_turns_warnings_into_exit_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(composition, "open_check_service", fake_open_check_service)
    (tmp_path / "requirements.txt").write_text("requests\nmypkg @ ./local\n", encoding="utf-8")
    assert cli.main(["check"]) == 0
    assert cli.main(["--strict", "check"]) == 2


def test_unexpected_errors_exit_three(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: object) -> None:
        raise RuntimeError

    assert project.is_dir()
    monkeypatch.setattr(composition, "open_check_service", boom)
    assert cli.main(["check"]) == cli.ERROR


def _recorder(ran: list[list[str]]) -> Callable[[Sequence[str]], int]:
    def record(argv: Sequence[str]) -> int:
        ran.append(list(argv))
        return 0

    return record


def test_install_wrapper_stops_a_blocked_install(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ran: list[list[str]] = []
    monkeypatch.setattr(cli, "run_real_installer", _recorder(ran))
    assert project.is_dir()
    assert cli.main(["pip", "install", "evil-pkg"]) == 1
    assert ran == []
    assert "install stopped" in capsys.readouterr().err


def test_install_wrapper_runs_the_installer_when_clean(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[list[str]] = []
    monkeypatch.setattr(cli, "run_real_installer", _recorder(ran))
    assert project.is_dir()
    assert cli.main(["pip", "install", "requests"]) == 0
    assert cli.main(["npm", "test"]) == 0  # not an install: passes straight through
    assert ran == [["pip", "install", "requests"], ["npm", "test"]]


def test_install_wrapper_checks_referenced_manifests(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "run_real_installer", lambda _: 0)
    assert project.is_dir()
    assert cli.main(["pip", "install", "-r", "requirements.txt"]) == 1


def test_missing_installer_is_a_usage_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _: None)
    assert cli.run_real_installer(["pip", "install", "x"]) == cli.ERROR


def test_refresh_commands_print_counts(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def counts() -> dict[str, int]:
        return {"pypi": 1}

    monkeypatch.setattr(composition, "refresh_popularity", counts)
    monkeypatch.setattr(composition, "refresh_snapshot", counts)
    assert cli.main(["refresh-popularity"]) == 0
    assert cli.main(["refresh-snapshot"]) == 0
    assert capsys.readouterr().out.count('"pypi": 1') == 2


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out == f"slopguard {version('slopguard')}\n"


def test_packaged_version_matches_metadata() -> None:
    assert slopguard.__version__ == version("slopguard")


def test_environment_configures_data_dir_and_contact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SLOPGUARD_HOME", str(tmp_path))
    monkeypatch.setenv("SLOPGUARD_CONTACT", "  ")
    assert data_dir() == tmp_path
    assert contact() is None
    with pytest.raises(ValueError, match="SLOPGUARD_CONTACT"):
        composition._registries(offline=False)
    monkeypatch.setenv("SLOPGUARD_CONTACT", "tests@example.invalid")
    assert contact() == "tests@example.invalid"


async def test_offline_composition_never_reaches_the_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SLOPGUARD_HOME", str(tmp_path))
    options = CliOptions(offline=True)
    async with open_check_service(options, [], tmp_path) as service:
        collected = collect({"requirements.txt": "requests\n"}, parsers().manifests)
        report = await service.check(collected.by_requirement)
    (finding,) = report.findings
    assert finding.kind.value == "unverified"  # nothing cached, no network: warn, not allow
    assert report.exit_code().value == 0


def _git(repo: Path, *args: str) -> None:
    git = shutil.which("git")
    assert git is not None
    subprocess.run([git, "-C", str(repo), *args], check=True, capture_output=True)  # noqa: S603


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_git_baseline_and_history(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "tests@example.invalid")
    _git(tmp_path, "config", "user.name", "tests")
    (tmp_path / "requirements.txt").write_text("requests\nflask\n", encoding="utf-8")
    _git(tmp_path, "add", "requirements.txt")
    _git(tmp_path, "commit", "-q", "-m", "base")
    assert revision_exists(tmp_path, "HEAD")
    assert not revision_exists(tmp_path, "no-such-branch")
    names = names_at(tmp_path, "HEAD", ["requirements.txt", "missing.txt"], parsers().manifests)
    assert {n.value for n in names} == {"requests", "flask"}
    history = GitLockfileHistory(names)
    pypi = parsers().ecosystems.get(next(iter(names)).ecosystem)
    assert history.seen_before(pypi.name("flask"))
    assert history.seen_before(PackageName(pypi.id, "numpy")) is False
    assert GitLockfileHistory(None).seen_before(pypi.name("flask")) is None
    assert not revision_exists(tmp_path, "--all")


def test_git_inputs_are_validated(tmp_path: Path) -> None:
    for bad in ("--output=x", "-p", "a..b", "", "x" * 300):
        assert not valid_revision(bad)
    assert valid_revision("origin/main")
    assert valid_revision("HEAD~1")
    assert git_show(tmp_path, "HEAD", "../outside.txt") is None
    assert git_show(tmp_path, "HEAD", "/etc/passwd") is None
    assert git_show(tmp_path, "--evil", "requirements.txt") is None


def test_cli_module_imports_nothing_heavy() -> None:
    """Lazy imports keep cold start low: the entry module loads no runtime dependencies."""
    probe = (
        "import sys, slopguard.interfaces.cli;"
        "heavy = {'asyncio', 'httpx', 'pydantic', 'yaml', 'rapidfuzz', 'sqlite3',"
        " 'importlib.metadata'};"
        "print(sorted(heavy & set(sys.modules)))"
    )
    completed = subprocess.run(  # noqa: S603
        [sys.executable, "-c", probe], capture_output=True, text=True, check=True
    )
    assert completed.stdout.strip() == "[]"


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_diff_mode_end_to_end(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _git(project, "init", "-q")
    _git(project, "config", "user.email", "tests@example.invalid")
    _git(project, "config", "user.name", "tests")
    (project / "requirements.txt").write_text("evil-pkg\nrequests\n", encoding="utf-8")
    _git(project, "add", "requirements.txt")
    _git(project, "commit", "-q", "-m", "base")
    (project / "requirements.txt").write_text(REQUIREMENTS, encoding="utf-8")
    assert cli.main(["check", "--diff", "HEAD", "--format", "json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["summary"]["unchanged"] == 2
    assert "evil-pkg" not in {f["name"] for f in report["findings"]}


@pytest.mark.parametrize(("status", "total"), [(200, 4_738_442), (404, None)])
@respx.mock
async def test_refresh_stores_popularity_and_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: int, total: int | None
) -> None:
    monkeypatch.setenv("SLOPGUARD_HOME", str(tmp_path))
    monkeypatch.setenv("SLOPGUARD_CONTACT", "tests@example.invalid")
    respx.get(TOP_PYPI_URL).respond(200, json=load_fixture("popularity/top_pypi_head.json"))
    respx.get(url__startswith=NPM_SEARCH_URL).respond(
        200, json=load_fixture("npm/search_sample.json")
    )
    respx.get("https://pypi.org/simple/").respond(
        200, json=load_fixture("pypi/simple_index_head.json")
    )
    respx.get(REPLICATE_DB_URL).respond(
        status, json={"db_name": "registry", "doc_count": 4_738_442, "update_seq": 153279239}
    )
    counts = await composition.refresh_popularity()
    assert counts["pypi"] > 0
    assert counts["npm"] > 0
    refreshed = await composition.refresh_snapshot()
    assert refreshed["pypi"] > 0
    assert refreshed["npm"] == counts["npm"]  # the partial npm snapshot is the popularity seeds
    assert composition.data_dir() == tmp_path
    _assert_snapshots(tmp_path / "snapshot.sqlite", total)


def _assert_snapshots(path: Path, total: int | None) -> None:
    store = SqliteNameSnapshot(connect(path))
    npm = store.metadata(NPM)
    assert npm is not None
    assert npm.completeness is SnapshotCompleteness.PARTIAL
    assert (npm.total.count if npm.total else None) == total  # replicate down: coverage unknown
    assert store.completeness(PYPI) is SnapshotCompleteness.COMPLETE


def test_refresh_wrote_the_local_stores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Runs the refresh through the CLI entry point (sync), then inspects the data directory."""
    monkeypatch.setenv("SLOPGUARD_HOME", str(tmp_path))
    monkeypatch.setenv("SLOPGUARD_CONTACT", "tests@example.invalid")
    with respx.mock:
        respx.get(TOP_PYPI_URL).respond(200, json=load_fixture("popularity/top_pypi_head.json"))
        respx.get(url__startswith=NPM_SEARCH_URL).respond(
            200, json=load_fixture("npm/search_sample.json")
        )
        assert cli.main(["refresh-popularity"]) == 0
    assert (tmp_path / "popularity.sqlite").is_file()


def test_snapshot_round_trip_through_the_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SLOPGUARD_HOME", str(tmp_path))
    monkeypatch.setenv("SLOPGUARD_CONTACT", "tests@example.invalid")
    with respx.mock:
        respx.get("https://pypi.org/simple/").respond(
            200, json=load_fixture("pypi/simple_index_head.json")
        )
        assert cli.main(["refresh-snapshot"]) == 0
    dest = tmp_path / "out"
    assert cli.main(["export-snapshot", "--dest", str(dest)]) == 0
    written = Path(json.loads(capsys.readouterr().out.splitlines()[-1])["file"])
    assert written.parent == dest
    assert written.name.startswith("snapshot-pypi-")
    assert cli.main(["export-snapshot", "--ecosystem", "npm", "--dest", str(dest)]) == cli.ERROR
