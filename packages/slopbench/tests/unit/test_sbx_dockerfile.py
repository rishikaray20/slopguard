"""Static checks of sandbox/Dockerfile (R7): what the image build cannot be trusted to keep.

The image is never built in the tests (DEFERRED D2); these checks read the file only.
"""

import json
import re

from sb_support import REPO

DOCKERFILE = (REPO / "sandbox" / "Dockerfile").read_text(encoding="utf-8")


def instructions() -> list[tuple[str, str]]:
    """Return (keyword, arguments) per instruction, with continuation lines joined."""
    joined = re.sub(r"\\\n", " ", DOCKERFILE)
    lines = (line.strip() for line in joined.splitlines())
    return [
        (line.split(None, 1)[0].upper(), line.split(None, 1)[1] if " " in line else "")
        for line in lines
        if line and not line.startswith("#")
    ]


def test_the_base_image_is_pinned_by_digest() -> None:
    images = [args for keyword, args in instructions() if keyword == "FROM"]
    assert len(images) == 1
    assert re.fullmatch(r"[\w./:-]+@sha256:[0-9a-f]{64}", images[0])


def test_the_final_user_is_the_numeric_non_root_agent() -> None:
    users = [args for keyword, args in instructions() if keyword == "USER"]
    assert users[-1] == "10001:10001"
    uid, gid = (int(part) for part in users[-1].split(":"))
    assert uid != 0
    assert gid != 0


def test_nothing_is_downloaded_at_build_time() -> None:
    for keyword, args in instructions():
        assert keyword != "ADD", "use COPY: ADD can fetch URLs and unpack archives"
        assert not re.search(r"\b(curl|wget)\b", args), args
        assert "://" not in args, args


def test_pip_is_uninstalled_and_every_installer_entry_point_removed() -> None:
    runs = " ".join(args for keyword, args in instructions() if keyword == "RUN")
    assert "pip uninstall --yes pip" in runs
    assert "/usr/local/bin/pip*" in runs
    assert "--require-hashes" in runs


def test_the_shim_wrappers_come_first_on_path() -> None:
    env = " ".join(args for keyword, args in instructions() if keyword == "ENV")
    assert "PATH=/opt/shim/bin:" in env


def test_pythonsafepath_is_not_set_image_wide() -> None:
    """Set per ``python -m pip`` exec instead: image-wide it breaks sibling imports (ADR 0010)."""
    assert "PYTHONSAFEPATH" not in DOCKERFILE


def test_pid_1_ignores_sigchld_so_reaped_orphans_leave_no_zombies() -> None:
    (command,) = [args for keyword, args in instructions() if keyword == "CMD"]
    argv = json.loads(command)
    assert argv[:3] == ["python", "-P", "-c"]
    assert "signal.SIGCHLD, signal.SIG_IGN" in argv[3]
    compile(argv[3], "<pid1>", "exec")
