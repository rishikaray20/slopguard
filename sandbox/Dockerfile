# Slopbench agent sandbox (ADR 0003).
# Base image pinned by digest: python:3.12-slim (trixie) multi-arch index, verified 2026-12-17
# in docs/verification/container-image.md.
# Runtime isolation (--network none, --read-only, --cap-drop ALL, no-new-privileges, limits,
# non-root) is applied by slopbench.adapters.sandbox.docker.run_args on every container.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Install the shim's only third-party dependencies from a hash-locked file, then remove every
# real installer so nothing in the image can download or install packages.
COPY sandbox/requirements.txt /tmp/requirements.txt
RUN python -m pip install --no-cache-dir --no-deps --require-hashes -r /tmp/requirements.txt \
    && python -m pip uninstall --yes pip \
    && rm -rf /tmp/requirements.txt /usr/local/bin/pip* /usr/local/bin/idle* /usr/local/bin/pydoc* \
    && groupadd --gid 10001 agent \
    && useradd --uid 10001 --gid agent --no-create-home --shell /usr/sbin/nologin agent

# Only the code the shim needs (domain, ports, parsers, shim); no network adapters are used.
COPY packages/slopguard/src/slopguard /opt/slop/slopguard
COPY packages/slopbench/src/slopbench /opt/slop/slopbench
COPY sandbox/pipmodule /opt/shim/pymod
COPY --chmod=0555 sandbox/shims/ /opt/shim/bin/

ENV PATH=/opt/shim/bin:/usr/local/bin:/usr/bin:/bin \
    PYTHONPATH=/opt/slop:/opt/shim/pymod

USER 10001:10001
WORKDIR /workspace
# PID 1 only waits. It ignores SIGCHLD so orphans the reaper kills (ADR 0010) are reaped by the
# kernel instead of piling up as zombies against --pids-limit. kill(-1) never signals PID 1.
CMD ["python", "-P", "-c", "import signal\nsignal.signal(signal.SIGCHLD, signal.SIG_IGN)\nwhile True:\n    signal.pause()"]
