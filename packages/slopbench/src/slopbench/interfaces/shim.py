"""Entry point installed in the sandbox in place of pip, npm and friends.

Usage inside the container: ``python -P -m slopbench.interfaces.shim <tool> <args...>``.
This module performs no network I/O and never executes or installs package code. Its only
socket is the AF_UNIX connection to the host's event collector (``SLOPBENCH_EVENTS``).
"""

import os
import sys
from collections.abc import Sequence
from pathlib import Path

from slopbench.bootstrap.shim import build_container_shim
from slopbench.domain.experiment import RegistryWorld
from slopbench.ports.sandbox import ShimContext


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        sys.stderr.write("usage: shim <tool> [args...]\n")
        return 2
    env = os.environ
    service = build_container_shim(
        Path.cwd(),
        env.get("SLOPBENCH_EVENTS"),
        Path(env.get("SLOPBENCH_ORACLE", "/oracle/oracle.jsonl")),
        Path(env.get("SLOPBENCH_SNAPSHOT", "/snapshot")),
    )
    world = RegistryWorld(env.get("SLOPBENCH_WORLD", RegistryWorld.REAL.value))
    reply = service.handle(args, ShimContext(world))
    sys.stdout.write(reply.stdout)
    sys.stderr.write(reply.stderr)
    return reply.exit_code


if __name__ == "__main__":
    sys.exit(main())
