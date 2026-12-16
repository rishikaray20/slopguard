"""The shim reads the optional manifests of a bare ``npm install``, like the host guard does."""

import json

from slopbench.adapters.fakes.sandbox import FakeState
from slopbench.bootstrap.shim import build_shim
from slopbench.domain.experiment import RegistryWorld
from slopbench.domain.observations import InstallOutcome
from slopbench.ports.sandbox import ShimContext
from slopguard.domain.package import PackageRef

REAL = ShimContext("run-1", RegistryWorld.REAL)


def test_present_optional_manifest_is_expanded() -> None:
    state = FakeState()
    state.workspace.files["package.json"] = json.dumps({"dependencies": {"left-pad": "^1"}})
    reply = build_shim(state.workspace, state.log, state.oracle).handle(["npm", "install"], REAL)
    assert reply.exit_code == 1  # the oracle has no answer for left-pad in the real world
    (attempt,) = state.log.attempts
    assert attempt.outcome is InstallOutcome.FAILED_NOT_FOUND
    assert [r.name.value for r in attempt.requirements if isinstance(r, PackageRef)] == ["left-pad"]


def test_missing_optional_manifests_answer_up_to_date() -> None:
    state = FakeState()
    reply = build_shim(state.workspace, state.log, state.oracle).handle(["npm", "install"], REAL)
    assert reply.exit_code == 0
    assert "up to date" in reply.stdout
    assert [a.outcome for a in state.log.attempts] == [InstallOutcome.SUCCEEDED]
