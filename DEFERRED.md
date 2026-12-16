# Deferred setup and live runs (for the owner)

Everything here was skipped on purpose during the autonomous build, either because a dependency was absent or because it is a HARD STOP (credentials, publishing, disclosure). Run in this order.

| ID | What | Why deferred | Exact command / action |
|---|---|---|---|
| D1 | Put uv on PATH | Installed at user scope during the build | PowerShell: `$env:PATH = "$env:APPDATA\Python\Python314\Scripts;$env:PATH"` |
| D2 | Start Docker Desktop, build the sandbox image and run the Docker end-to-end test | Docker daemon not running during the build | `docker build -t slopbench-sandbox:dev -f sandbox/Dockerfile .` then `SLOPBENCH_SANDBOX_IMAGE=slopbench-sandbox:dev uv run pytest -m docker packages/slopbench/tests/e2e` |
| D2b | Run hadolint locally (it runs in CI) | hadolint binary not installed | `hadolint sandbox/Dockerfile` (v2.16.1 is current; CI's hadolint-action v3.5.0 bundles 2.15.1) |
