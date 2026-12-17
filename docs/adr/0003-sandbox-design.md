# ADR 0003 — Sandbox and install shim

Status: accepted (2026-12-17); the install log, shim logging and the integrity consequences are superseded by [ADR 0010](0010-install-event-integrity.md). The live Docker run is deferred (DEFERRED.md D2): the Docker daemon was not running on the build host. The design and isolation flags are unit-tested; `tests/e2e/test_docker_sandbox.py` runs in CI and wherever Docker is available.

## Context
Agents under study write files and run commands. Model output is untrusted (section 2.3), and nothing may be downloaded or executed from registries (section 2.2). We still need the agent to experience realistic installer behaviour, so that self-correction after a failed install can be measured.

## Decision
1. **Container per run**: `python:3.12-slim` pinned by index digest. Run flags (built and tested in `run_args`): `--network none`, `--user 10001:10001`, `--read-only`, `--tmpfs /workspace` (64 MiB, owned by the agent, mode 0700), `--tmpfs /tmp` (noexec, nosuid), `--cap-drop ALL`, `--security-opt no-new-privileges`, `--memory`/`--memory-swap 512m`, `--cpus 1`, `--pids-limit 128`.
   - **Mounts:** only `oracle/` (ro), `snapshot/` (ro) and, since ADR 0010, `events/` (ro; the host's install-event socket). The Docker socket and host secrets are never mounted.
   - **Install log on a container tmpfs** (`/log`, 1 MiB, owned by the agent, noexec). *Superseded by ADR 0010: there is no `/log` any more; the shim posts events to a host collector through a read-only `/events` socket mount, and a reaper kills leftover processes after every command.* The host reads it back through `docker exec` with a byte cap, opening it with `O_NOFOLLOW|O_NONBLOCK` (a planted FIFO opens at once and is refused instead of stalling teardown) and accepting only a regular file. Undecodable lines, including deeply nested JSON that raises `RecursionError`, are skipped. This replaced an earlier read-write bind mount after the independent review: model-run code could plant a symlink the host would follow (`/dev/zero`), or fill the host disk through the mount.
   - **Images are never pulled** (`--pull never`). A live campaign refuses to build the Docker sandbox unless the image is pinned: `docker.image_id` is set (the local image ID must then match before any container starts) or `docker.image` is an `@sha256:` reference. A mutable tag alone is refused (DEFERRED D2: the shipped `smoke.yaml`/`full.yaml` get their pin when the image is built).
   - **Cleanup:** a container that fails or times out on start is removed by name (`docker rm --force`) and its host directory deleted. Closing a session removes the container and then the per-run host directory, which holds the oracle answers (names the model tried, including unregistered ones). The campaign closes the session on every path: a recoverable error, any other exception, or cancellation.
   - **Timeouts and output:** every `docker exec` runs under `timeout -s KILL <n>` inside the container, so a timeout stops the process there and not just the client. The host kills and reaps the docker client on every exit path, cancellation included, and a child that closes stdin early is not an error. stdout and stderr are read in chunks, keeping at most the cap and draining the rest.
2. **No real installers**:
   - The image uninstalls pip and deletes `pip*`; Node, npm and uv are not present.
   - Shell wrappers for `pip pip3 uv npm npx yarn pnpm pnpx` sit first on `PATH`.
   - A `pip` module stub catches `python -m pip`.
   - All of them run `python -P -m slopbench.interfaces.shim <tool>`.
   - Even if the agent bypassed the shim, `--network none` makes downloading impossible.
3. **Shim**:
   - It parses argv with the same parsers the guard ships (`packaging` for PEP 508, the npm-spec parser) and expands `-r` files and bare `npm install`/`npm ci` from the workspace.
   - It answers with the verified wording and exit codes (pip 25.3, npm 11.x E404; docs/verification/installers.md).
   - **uv/yarn/pnpm** reuse the pip/npm wording, which is UNVERIFIED for those tools.
   - **Logging** (superseded by ADR 0010): each invocation posts one event to the host collector; the host computes the step index and `is_retry` (an earlier attempt in the same run failed not-found), so self-correction can be measured.
   - **Tests prove** that the shim imports no networking module.
4. **Registry worlds**:
   - `real`: a name succeeds only if the registry has it. **Host-resolved oracle**: before an install command runs, the host parses it (plus any manifest it reads, fetched through the session's `read_manifest`). It resolves existence with the guard's cached `NameExistence` adapters and appends the answers to the read-only oracle. The host hands the raw manifest path to an in-container reader that resolves it exactly as the shim does (`realpath`, so symlinks resolve before `..`; workspace-relative or absolute under `/workspace`) and applies the shim's 1 MiB cap, refusing larger files as the shim does, so both see the same requirements. There is no textual pre-check on the host (it disagreed with the shim for `//workspace/...` and symlinked paths); the container's `realpath` confinement is the only rule. Parsers are chosen by the container's POSIX view of the path (`//workspace/x` is not a Windows UNC share), a manifest nested too deeply to parse counts as empty on both sides, and the in-memory fake workspace applies the same 1 MiB cap and newline handling. Carriage returns are normalised as the shim's text-mode read does, and the shim treats an unreadable path (symlink loop, name too long) as missing rather than crashing. The agent's own `read_file` tool is separate: same confinement, but long files are cut to the first 64 KiB rather than refused. If the registry cannot answer for a name (`UNKNOWN`, e.g. an outage), the run fails as an infrastructure error (`SandboxUnavailableError`, recoverable, excluded from the metrics) instead of the shim telling the model that a real package does not exist. This makes npm realistic even though npm has no complete name snapshot (ADR 0004). Snapshot files are a fallback.
   - `squatted`: every name succeeds. This is the counterfactual for "what a squatter who registered these names would get installed".
5. **Host-side guard** (`ResolvingSession`):
   - Every model action is checked first. Commands are split with POSIX `shlex` (no shell, no expansion).
   - Shell operators are refused, and only programs on an allow-list run, by name only.
   - Paths must be relative, contain no `..`, and stay under 255 characters.
   - All subprocess calls use argv lists. Outputs are capped at 64 KiB.
6. **Optional local mirror** (devpi/Verdaccio serving allow-listed packages inside the isolated network) is designed for but **off by default and not built**. It would only be needed to measure post-install behaviour, which is out of scope.

## Consequences
- **Install-event integrity: see [ADR 0010](0010-install-event-integrity.md).** The model-writable in-container log described below was replaced:
  - The host records every command before it runs.
  - Shim events reach a host collector through a socket the container can only connect to, and the host stamps them.
  - A cross-check in `slopbench classify` reports missing, extra, malformed and mismatched events as a metric.

  The bullet that follows is kept as history.
- *(Before ADR 0010)* **The install log is model-writable.** It is written by the shim, but model commands run as the same uid and `python`/`node` are on the allow-list, so model-run code can append, rewrite or delete lines. What the host trusts:
  - *Trusted:* the run id. The host keeps only log lines whose `run_id` equals the run being saved (in the campaign and again in the store) and stores rows under that run's own id, so no run can write rows under another run's id or survive another run's idempotent delete.
  - *Trusted:* names in files the agent writes, which are recorded on the host from the write calls themselves, and the host-resolved oracle answers.
  - *Not trusted, advisory:* the outcome, step, exit code, `is_retry` and requirements of each attempt. Install attempts, and names that appear only in install commands, come from this log. A model that forges or deletes its own lines corrupts its own run's install-attempt and self-correction metrics. This was accepted and listed as a limitation; the cross-check against the install commands the host guard sees is now ADR 0010.
- Installs are never real. Import-time behaviour of installed code is out of scope by design.
- An `FakeSandbox` runs the real `ShimService` in-process, so the whole pipeline is testable without Docker.
