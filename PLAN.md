# Slopguard build plan

Status legend: ☐ todo · ◐ in progress · ☑ done (with commit) · ⏸ live part deferred (see DEFERRED.md)

| # | Milestone | Done when | Status |
|---|---|---|---|
| M0 | Environment check and plan | ENVIRONMENT.md, PLAN.md, PROGRESS.md, DEFERRED.md, ADR 0001 committed | ☑ |
| M1 | Scaffold and quality gates | uv workspace with two packages; ruff/mypy/pytest/import-linter/vulture/deptry/xenon/jscpd/detect-secrets/zizmor configured (xenon rank B still allows CC 10, so the strict gate `tools/check_complexity.py` now enforces CC < 10 on src, tests and tools/); CI workflow SHA-pinned with least privilege; Makefile targets; a trivial domain test passes all gates | ☑ |
| M2 | Domain model | Ecosystem strategies, PackageName/PackageRef/VersionSpec, verdicts, risk types, Task/AgentRun/RegistrySnapshot with invariants; hypothesis tests for normalisation and validation | ☑ |
| M3 | Registry adapters, cache, snapshot | Shared HTTP base (retries, Retry-After, jitter, ETag, size cap, UA, same-host redirects); PyPI + npm adapters behind NameExistence/ReleaseHistory/DownloadStats; SQLite cache with fetch timestamps and negative TTL; dated RegistrySnapshot export; contract tests on fakes + respx fixtures; ADR 0002, 0004 | ☑ |
| M4 | Malicious feed and popularity | OSV querybatch adapter (MAL- ids); top-pypi-packages and npm download popularity indexes; cached and snapshotted | ☑ |
| M5 | Sandbox and install shim | Digest-pinned hadolint-clean Dockerfile with every §2.4 control; shims for pip/pip3/python -m pip/uv/npm/npx/yarn/pnpm; real/squatted worlds; JSONL log; never downloads; ADR 0003; Docker E2E test (auto-skipped without Docker) | ☑ ⏸ (Docker E2E deferred, D2) |
| M6 | Task bank and prompts | ≥200 Python+JS tasks with metadata and provenance; versioned chat/agent/instruction-file templates loaded by id+version with hashes | ☑ |
| M7 | Agent runner, campaign, results store | Ollama CodingAgent (native tools + JSON fallback) and FakeAgent behind one port; allow-listed sandboxed executor; mention extraction by source; resumable deterministic-run-id campaign from YAML; DuckDB raw tables; ADR 0005 | ☑ ⏸ (live smoke deferred, D4–D7) |
| M8 | Classifier and labelled set | Point-in-time HallucinationVerdict; 4-stratum labelled set split by task into dev/test | ☑ |
| M9 | Risk signals and scorer | 8 RiskSignal classes in a registry; GuardService (strategy + composite, lazy cost order, short-circuit); policy YAML; weights fitted on dev only and frozen; ADR 0006, 0009; benchmarks | ☑ ⏸ (weights are documented priors; live refit deferred, D10) |
| M10 | Delivery surfaces | CLI check / pip / npm wrappers, text/JSON/SARIF, exit codes, diff mode; pre-commit hook; composite GitHub Action + example; golden tests; ADR 0008 | ☑ |
| M11 | Evaluation and statistics | Baselines + ablations; guard and measurement metrics; clustered bootstrap CIs, McNemar, Holm, effect sizes; `make report` regenerates tables/figures/LaTeX macros from raw results | ☑ ⏸ (fake data; live run deferred, D13) |
| M12 | Disclosure and dataset policy | OSV draft generator, registry templates, disclosure log, README section, ADR 0007, aggregate-only dataset scripts | ☑ |
| M13 | Paper, docs, release prep | acmart paper with generated macros and figures; blog draft; README; release workflows (trusted publishing, CycloneDX SBOM, attestations), Marketplace metadata; independent review fixed | ☑ ⏸ (paper build deferred, D17; release deferred, D16) |

## Carried checklist
- [x] Empty section 2 of `tools/vulture_allowlist.py` (pending building blocks: snapshot preload/export, `Assessment.allow_listed`, `InstallRequest.reads_manifest`); must be empty before M13 ends.
- [x] M10 adds `slopguard refresh-popularity` (DEFERRED D11) and `refresh-snapshot`.
