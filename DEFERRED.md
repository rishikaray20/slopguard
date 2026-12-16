# Deferred setup and live runs (for the owner)

Everything here was skipped on purpose during the autonomous build, either because a dependency was absent or because it is a HARD STOP (credentials, publishing, disclosure). Run in this order.

| ID | What | Why deferred | Exact command / action |
|---|---|---|---|
| D1 | Put uv on PATH | Installed at user scope during the build | PowerShell: `$env:PATH = "$env:APPDATA\Python\Python314\Scripts;$env:PATH"` |
| D2 | Start Docker Desktop, build the sandbox image and run the Docker end-to-end test | Docker daemon not running during the build | `docker build -t slopbench-sandbox:dev -f sandbox/Dockerfile .` then `SLOPBENCH_SANDBOX_IMAGE=slopbench-sandbox:dev uv run pytest -m docker packages/slopbench/tests/e2e` |
| D2b | Run hadolint locally (it runs in CI) | hadolint binary not installed | `hadolint sandbox/Dockerfile` (v2.16.1 is current; CI's hadolint-action v3.5.0 bundles 2.15.1) |
| D3 | Set the registry contact address used in the User-Agent (section 2 rule 5) | It is a personal detail; the build must not invent one | Edit `registry.contact` in `config/smoke.yaml` and `config/full.yaml` (placeholder `CONTACT-EMAIL-NOT-CONFIGURED`; live registry mode refuses to start until it is set). Also replace `OWNER` in `packages/slopguard/pyproject.toml` `[project.urls]` |
| D4 | Install Ollama (loopback only) | Not installed on the build host; installing system software is out of scope | https://ollama.com/download, then confirm `curl http://127.0.0.1:11434/api/tags` answers |
| D5 | Pull the pinned models and check digests | Needs D4; about 14 GB download | `ollama pull qwen2.5-coder:7b`, `ollama pull llama3.1:8b`, `ollama pull deepseek-coder:6.7b`, then `ollama list`: IDs must start `dae161e27b0e`, `46e0c10c039e`, `ce298d984115` (full digests in `config/smoke.yaml`; the campaign also checks `/api/tags`) |
| D6 | Verify deepseek-coder:6.7b release date | Only "Oct/Nov 2023" could be established; UNVERIFIED | Find the first public release date of DeepSeek-Coder 6.7B (model card / announcement), add `release_date` to both configs, record it in `docs/verification/ollama.md` |
| D7 | Live smoke campaign | Needs D2, D3, D5 | `uv run slopbench campaign --config config/smoke.yaml` (resumable; rerun the same command after an interruption) |
| D8 | Full live campaign | Needs D7 to look sane; many hours on this host | `uv run slopbench campaign --config config/full.yaml` |
| D9 | Run gitleaks locally (it runs in CI) | gitleaks binary not installed; `.gitleaks.toml` allow-list untested locally | `gitleaks git --redact --no-banner .` (v8.30.1 as in CI) |
| D10 | Refit guard weights and thresholds on the live labelled set | Only fake data existed; the shipped default uses documented priors (ADR 0009) | After D8: `uv run slopbench classify --config config/full.yaml`, `uv run slopbench label --config config/full.yaml`, `uv run slopbench fit-policy --config config/full.yaml`, then review `results/full/fitted-policy.yaml` before copying values into `packages/slopguard/src/slopguard/data/default_policy.yaml` |
| D11 | Populate the live popularity index (top PyPI list + npm search) | Network fetch with the contact User-Agent; needs D3 | `uv run slopguard refresh-popularity` (added in M10) |
