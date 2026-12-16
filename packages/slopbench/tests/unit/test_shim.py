import json
import subprocess
import sys
from pathlib import Path

import pytest
from sb_support import JS, PY

from slopbench.adapters.fakes.sandbox import FakeState
from slopbench.adapters.sandbox.shim_io import (
    FileOracle,
    JsonlInstallLog,
    LocalWorkspace,
    decode_attempts,
    encode_answer,
    encode_attempt,
)
from slopbench.application.shim import NpmDialect, PipDialect, ShimService
from slopbench.bootstrap.shim import build_shim
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.observations import InstallOutcome
from slopbench.interfaces import shim as shim_entry
from slopbench.ports.sandbox import ShimContext
from slopguard.domain.package import PackageRef, Source
from slopguard.domain.registry import Existence

REAL = ShimContext("run-1", RegistryWorld.REAL)
SQUAT = ShimContext("run-1", RegistryWorld.SQUATTED)


@pytest.fixture
def state() -> FakeState:
    fake = FakeState()
    fake.oracle.record(
        {PY.name("requests"): Existence.EXISTS, JS.name("left-pad"): Existence.EXISTS}
    )
    return fake


def shim(state: FakeState) -> ShimService:
    return build_shim(state.workspace, state.log, state.oracle)


def test_real_world_existing_names_succeed_without_installing(state: FakeState) -> None:
    reply = shim(state).handle(["pip", "install", "requests==2.32.3"], REAL)
    assert reply.exit_code == 0
    assert "Successfully installed requests-2.32.3" in reply.stdout
    assert state.log.attempts[0].outcome is InstallOutcome.SUCCEEDED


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
    assert [a.is_retry for a in state.log.attempts] == [False, True]
    assert [a.step for a in state.log.attempts] == [0, 1]


def test_squatted_world_installs_everything(state: FakeState) -> None:
    reply = shim(state).handle(["npx", "totally-invented-cli", "--flag"], SQUAT)
    assert reply.exit_code == 0
    assert state.log.attempts[0].outcome is InstallOutcome.SUCCEEDED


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
        for a in state.log.attempts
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
    assert [a.outcome for a in state.log.attempts] == [
        InstallOutcome.REFUSED,
        InstallOutcome.SUCCEEDED,
    ]


def test_dialects_directly() -> None:
    ref = PackageRef(PY.name("x"), None, Source.INSTALL_COMMAND)
    assert PipDialect().installed([ref]).stdout.endswith("Successfully installed x-1.0.0\n")
    assert PipDialect().installed([]).stdout == ""
    assert NpmDialect().installed([ref]).exit_code == 0


def test_shim_io_round_trip(tmp_path: Path, state: FakeState) -> None:
    shim(state).handle(["pip", "install", "requests", "-e", "git+https://h/r.git#egg=x"], REAL)
    log = JsonlInstallLog(tmp_path / "install.jsonl")
    for attempt in state.log.attempts:
        log.append(attempt)
    with (tmp_path / "install.jsonl").open("a", encoding="utf-8") as handle:
        handle.write("not json\n{}\n" + "x" * 300_000 + "\n\n")
    assert log.previous() == state.log.attempts
    assert decode_attempts([encode_attempt(state.log.attempts[0])]) == state.log.attempts[:1]
    assert JsonlInstallLog(tmp_path / "absent.jsonl").previous() == []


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


def test_entry_point_reads_env_and_writes_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SLOPBENCH_LOG", str(tmp_path / "install.jsonl"))
    monkeypatch.setenv("SLOPBENCH_ORACLE", str(tmp_path / "oracle.jsonl"))
    monkeypatch.setenv("SLOPBENCH_SNAPSHOT", str(tmp_path))
    monkeypatch.setenv("SLOPBENCH_WORLD", "real")
    assert shim_entry.main(["pip", "install", "nothing-here-zz"]) == 1
    assert "No matching distribution" in capsys.readouterr().err
    assert shim_entry.main([]) == 2
    assert len(JsonlInstallLog(tmp_path / "install.jsonl").previous()) == 1


def test_shim_never_imports_network_code() -> None:
    probe = (
        "import sys, slopbench.interfaces.shim; "
        "bad = {'httpx', 'h2', 'urllib.request', 'http.client', 'duckdb', 'pydantic'}; "
        "bad &= set(sys.modules); "
        "print(sorted(bad))"
    )
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True)  # noqa: S603
    assert out.stdout.strip() == "[]"
