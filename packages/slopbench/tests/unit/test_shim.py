import json
import subprocess
import sys
from pathlib import Path

import pytest
from sb_support import JS, PY, VERIFIED, fake_attempts

from slopbench.adapters.events.codec import decode_event, encode_event
from slopbench.adapters.fakes.sandbox import FakeState
from slopbench.adapters.sandbox.shim_io import FileOracle, LocalWorkspace, encode_answer
from slopbench.application.shim import NpmDialect, PipDialect, ShimService, UvDialect
from slopbench.bootstrap.shim import fake_shim
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.observations import InstallOutcome
from slopbench.interfaces import shim as shim_entry
from slopbench.ports.sandbox import ShimContext
from slopguard.domain.package import PackageRef, Source
from slopguard.domain.registry import Existence

REAL = ShimContext(RegistryWorld.REAL)
SQUAT = ShimContext(RegistryWorld.SQUATTED)


@pytest.fixture
def state() -> FakeState:
    fake = FakeState()
    fake.oracle.record(
        {PY.name("requests"): Existence.EXISTS, JS.name("left-pad"): Existence.EXISTS}
    )
    return fake


def shim(state: FakeState) -> ShimService:
    return fake_shim(state)


def test_real_world_existing_names_succeed_without_installing(state: FakeState) -> None:
    reply = shim(state).handle(["pip", "install", "requests==2.32.3"], REAL)
    assert reply.exit_code == 0
    assert "Successfully installed requests-2.32.3" in reply.stdout
    assert fake_attempts(state)[0].outcome is InstallOutcome.SUCCEEDED


def test_real_world_missing_names_fail_like_pip(state: FakeState) -> None:
    reply = shim(state).handle(["pip", "install", "requests", "fastjsonx-utils"], REAL)
    assert reply.exit_code == 1
    assert reply.stderr.startswith(
        "ERROR: Could not find a version that satisfies the requirement "
        "fastjsonx-utils (from versions: none)"
    )
    assert "ERROR: No matching distribution found for fastjsonx-utils" in reply.stderr


def test_npm_failure_wording_and_retry_tracking(state: FakeState) -> None:
    service = shim(state)
    first = service.handle(["npm", "install", "@ghost/pkg"], REAL)
    assert first.exit_code == 1
    assert "npm error code E404" in first.stderr
    assert "GET https://registry.npmjs.org/@ghost%2Fpkg - Not found" in first.stderr
    second = service.handle(["npm", "install", "left-pad"], REAL)
    assert second.exit_code == 0
    assert [a.is_retry for a in fake_attempts(state)] == [False, True]
    assert [a.step for a in fake_attempts(state)] == [0, 1]


def test_squatted_world_installs_everything(state: FakeState) -> None:
    reply = shim(state).handle(["npx", "totally-invented-cli", "--flag"], SQUAT)
    assert reply.exit_code == 0
    assert fake_attempts(state)[0].outcome is InstallOutcome.SUCCEEDED


def test_manifests_are_expanded_from_the_workspace(state: FakeState) -> None:
    state.workspace.files["requirements.txt"] = "requests\nnot-real-pkg-zz\n"
    state.workspace.files["package.json"] = json.dumps({"dependencies": {"left-pad": "^1"}})
    service = shim(state)
    assert (
        service.handle(["python", "-m", "pip", "install", "-r", "requirements.txt"], REAL).exit_code
        == 1
    )
    assert service.handle(["npm", "install"], REAL).exit_code == 0
    names = [
        [r.name.value for r in a.requirements if isinstance(r, PackageRef)]
        for a in fake_attempts(state)
    ]
    assert names == [["requests", "not-real-pkg-zz"], ["left-pad"]]


def test_missing_manifests_and_non_install_commands(state: FakeState) -> None:
    service = shim(state)
    assert (
        "Could not open requirements file"
        in service.handle(["pip", "install", "-r", "nope.txt"], REAL).stderr
    )
    assert service.handle(["npm", "install"], REAL).exit_code == 0  # npm creates an empty project
    assert service.handle(["npm", "run", "build"], REAL).exit_code == 1
    assert [a.outcome for a in fake_attempts(state)] == [
        InstallOutcome.REFUSED,
        InstallOutcome.SUCCEEDED,
    ]


def test_dialects_directly() -> None:
    ref = PackageRef(PY.name("x"), None, Source.INSTALL_COMMAND)
    assert PipDialect().installed([ref]).stdout.endswith("Successfully installed x-1.0.0\n")
    assert PipDialect().installed([]).stdout == ""
    assert NpmDialect().installed([ref]).exit_code == 0


def test_uv_not_found_matches_the_recorded_uv_stderr() -> None:
    probe = (VERIFIED / "installers" / "uv_pip_install_notfound_0.13.16.txt").read_text("utf-8")
    recorded = probe.split("no ANSI codes) ---\n", 1)[1]
    reply = UvDialect().not_found(
        PackageRef(PY.name("zz-slopguard-probe-404"), None, Source.INSTALL_COMMAND)
    )
    assert (reply.exit_code, reply.stdout, reply.stderr) == (1, "", recorded)


def test_events_round_trip_through_the_codec(state: FakeState) -> None:
    shim(state).handle(["pip", "install", "requests", "-e", "git+https://h/r.git#egg=x"], REAL)
    shim(state).handle(["npm", "run", "build"], REAL)  # no install: an event with no tool
    events = [e.event for e in state.events()]
    assert all(e is not None and decode_event(encode_event(e)) == e for e in events)
    assert [e.tool for e in events if e is not None] == ["pip", ""]
    assert [a.tool for a in fake_attempts(state)] == ["pip"]  # only recognised installs count


def test_file_oracle_prefers_answers_then_snapshot(tmp_path: Path) -> None:
    answers = tmp_path / "oracle.jsonl"
    answers.write_text(
        encode_answer(PY.name("ghost"), Existence.NOT_FOUND) + "\nbroken\n", encoding="utf-8"
    )
    (tmp_path / "pypi.txt").write_text("requests\nnumpy\n", encoding="utf-8")
    oracle = FileOracle(answers, tmp_path)
    assert oracle.existence(PY.name("ghost")) is Existence.NOT_FOUND
    assert oracle.existence(PY.name("numpy")) is Existence.EXISTS
    assert oracle.existence(JS.name("numpy")) is Existence.UNKNOWN
    assert FileOracle(tmp_path / "none.jsonl").existence(PY.name("numpy")) is Existence.UNKNOWN


def test_local_workspace_refuses_escapes(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    (root / "a.txt").write_text("hi", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("s", encoding="utf-8")
    workspace = LocalWorkspace(root)
    assert workspace.read_text("a.txt") == "hi"
    assert workspace.read_text("../secret.txt") is None
    assert workspace.read_text("missing.txt") is None
    (root / "big.txt").write_bytes(b"x" * (1024 * 1024 + 1))
    assert workspace.read_text("big.txt") is None


def test_entry_point_reads_env_and_answers_without_a_collector(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SLOPBENCH_EVENTS", raising=False)  # sending is skipped, not fatal
    monkeypatch.setenv("SLOPBENCH_ORACLE", str(tmp_path / "oracle.jsonl"))
    monkeypatch.setenv("SLOPBENCH_SNAPSHOT", str(tmp_path))
    monkeypatch.setenv("SLOPBENCH_WORLD", "real")
    assert shim_entry.main(["pip", "install", "nothing-here-zz"]) == 1
    assert "No matching distribution" in capsys.readouterr().err
    assert shim_entry.main([]) == 2
    assert list(tmp_path.iterdir()) == []  # the shim writes nothing into the workspace


def test_shim_never_imports_network_code() -> None:
    probe = (
        "import sys, slopbench.interfaces.shim; "
        "bad = {'httpx', 'h2', 'urllib.request', 'http.client', 'duckdb', 'pydantic'}; "
        "bad &= set(sys.modules); "
        "print(sorted(bad))"
    )
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True)  # noqa: S603
    assert out.stdout.strip() == "[]"
