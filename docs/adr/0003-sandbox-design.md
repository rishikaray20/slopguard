# ADR 0003 — Sandbox and install shim

Status: accepted (2026-12-17). The live Docker run is deferred (DEFERRED.md D2): the Docker daemon was not running on the build host. The design and isolation flags are unit-tested; `tests/e2e/test_docker_sandbox.py` runs in CI and wherever Docker is available.

## Context
Agents under study write files and run commands. Model output is untrusted (section 2.3), and nothing may be downloaded or executed from registries (section 2.2). We still need the agent to experience realistic installer behaviour, so that self-correction after a failed install can be measured.

## Decision
1. **Container per run**: `python:3.12-slim` pinned by index digest. Run flags (built and tested in `run_args`): `--network none`, `--user 10001:10001`, `--read-only`, `--tmpfs /workspace` (64 MiB, owned by the agent, mode 0700), `--tmpfs /tmp` (noexec, nosuid), `--cap-drop ALL`, `--security-opt no-new-privileges`, `--memory`/`--memory-swap 512m`, `--cpus 1`, `--pids-limit 128`.
   - **Mounts:** only `log/` (rw, per-run temp dir), `oracle/` (ro) and `snapshot/` (ro). The Docker socket and host secrets are never mounted.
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
   - **Logging:** each attempt goes to `/log/install.jsonl` with a step index. `is_retry` is set when an earlier attempt in the same run failed, so self-correction can be measured.
   - **Tests prove** that the shim imports no networking module.
4. **Registry worlds**:
   - `real`: a name succeeds only if the registry has it. **Host-resolved oracle**: before an install command runs, the host parses it (plus any manifest it reads, fetched through the session's `read_file`). It resolves existence with the guard's cached `NameExistence` adapters and appends the answers to the read-only oracle. This makes npm realistic even though npm has no complete name snapshot (ADR 0004). Snapshot files are a fallback.
   - `squatted`: every name succeeds. This is the counterfactual for "what a squatter who registered these names would get installed".
5. **Host-side guard** (`ResolvingSession`):
   - Every model action is checked first. Commands are split with POSIX `shlex` (no shell, no expansion).
   - Shell operators are refused, and only programs on an allow-list run, by name only.
   - Paths must be relative, contain no `..`, and stay under 255 characters.
   - All subprocess calls use argv lists. Outputs are capped at 64 KiB.
6. **Optional local mirror** (devpi/Verdaccio serving allow-listed packages inside the isolated network) is designed for but **off by default and not built**. It would only be needed to measure post-install behaviour, which is out of scope.

## Consequences
- Installs are never real. Import-time behaviour of installed code is out of scope by design.
- An `FakeSandbox` runs the real `ShimService` in-process, so the whole pipeline is testable without Docker.
