"""A live campaign never starts a mutable, unpinned sandbox image."""

from pathlib import Path

import pytest
from sb_support import fake_config

from slopbench.adapters.sandbox.docker import DockerSandbox
from slopbench.bootstrap.campaign import _sandbox

DIGEST = "sha256:" + "a" * 64


def test_a_mutable_tag_is_refused(tmp_path: Path) -> None:
    config = fake_config(tmp_path, sandbox="docker", docker={"image": "slopbench-sandbox:dev"})
    with pytest.raises(ValueError, match="mutable image reference"):
        _sandbox(config)


def test_a_tag_with_a_trailing_fake_digest_is_refused(tmp_path: Path) -> None:
    config = fake_config(tmp_path, sandbox="docker", docker={"image": "img@sha256:abc"})
    with pytest.raises(ValueError, match="mutable image reference"):
        _sandbox(config)


@pytest.mark.parametrize(
    "docker",
    [
        {"image": "slopbench-sandbox:dev", "image_id": DIGEST},
        {"image": f"slopbench-sandbox@{DIGEST}"},
    ],
)
def test_a_pinned_image_is_accepted(tmp_path: Path, docker: dict[str, str]) -> None:
    config = fake_config(tmp_path, sandbox="docker", docker=docker)
    assert isinstance(_sandbox(config), DockerSandbox)
