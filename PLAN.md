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

## Refinement pass 1

Brief: close the wrapper bypass class, add a resolver-backed install check, make the sandbox install log tamper-evident, and verify what can be verified without the owner. Owner-side items (DEFERRED D1–D5, D7–D18) are out of scope.

| # | Work item | Done when | Status |
|---|---|---|---|
| R1 | Default-deny option tables | Per tool and verb, an option table built from the tool's own `--help` (pip, npm, uv captured as versioned fixtures; yarn and pnpm from official docs, UNVERIFIED). Every option classified (harmless, takes a value, changes the package source, changes the target, forbidden). One table-driven parser shared by the wrapper and the harness shim. Abbreviations handled as the real parser does (pip prefix matching, verified by probe) or refused. Unknown options give exit 3 unless `--slopguard-allow-unknown` (logged). A test diffs each fixture, and the live `--help` when the tool is installed, against the table. | ☑ |
| R2 | Resolver-backed wrapper mode | After the R1 parse allows, the real tool resolves the full set without running package code (pip `--dry-run --report` binary-only; npm `--package-lock-only --ignore-scripts` in a throwaway copy; uv with `--no-build`), every resolved name goes through GuardService, transitive names block or warn by policy, unresolvable items follow policy (default block). Effective config read through the tool's own command; a non-default index is a finding (warn, block with `--strict`). `check` stays fast and offline-first. Falls back to parse-only with a notice when the tool or network is missing. Resolver latency recorded in docs/performance.md. ADR 0008 amended. | ☑ |
| R3 | Install-log integrity | Host executor keeps an append-only, sequence-numbered command record per run; shim events reach the host through a channel the agent cannot write (ADR); the classifier cross-checks host commands against shim events and reports mismatches as a metric. Fake agent that forges and deletes log lines is detected in tests. | ☑ |
| R4 | npm snapshot correctness | npm listing endpoints re-verified live (ADR 0004 updated). Domain invariant: a partial snapshot can only confirm existence, never give NOT_FOUND (property and contract tests). Coverage share stored in snapshot metadata and shown in reports. | ☑ |
| R5 | Dataset downloader redirects | GitHub release redirect host(s) verified; per-source exact redirect-host allow-list (https only, hop limit, no downgrade, no credentials across hosts); pinned SHA-256 manifest; tests for allowed redirect, disallowed host, downgrade, too many hops, checksum mismatch. | ☑ |
| R6 | Verify what needs no owner | D6 (deepseek-coder release date), SCORED DOI and pages, release facts R7/R8 and the D19 rows checked against primary sources or live read-only probes; results in docs/verification/, DEFERRED updated. | ☑ |
| R7 | Confidence without Docker | In-container read scripts and the shim run end to end on the host against temporary directories; a test renders the `docker run` argv and asserts every isolation control; Dockerfile static checks. | ☑ |
| Close-out | Independent bypass review | Up to three rounds by a reviewer that has not seen the reasoning, aimed at R1/R2/R3; every confirmed finding fixed with a regression test; PROGRESS, DEFERRED, README and ADRs current; all gates green; clean tree. | ☐ |
