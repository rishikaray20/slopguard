# slopguard

**Research question:** when AI coding agents write dependency files and run installs
themselves, how often do they reach for packages that do not exist, and can a pre-install
guard stop those names before an attacker who registers them ("slopsquatting") gets code onto
the machine?

<!-- slopbench:headline:start -->
> **Headline result: pending.** No live campaign has run yet (DEFERRED.md D7–D13). Every
> number this repository has produced so far comes from the synthetic fake agent and fake
> registry, and is labelled SYNTHETIC wherever it appears. `make report` followed by
> `uv run slopbench headline --config config/full.yaml` replaces this block with the measured
> result.
<!-- slopbench:headline:end -->

This repository has two parts:

- **slopbench** (`packages/slopbench`): a measurement harness. It runs local models as chat
  assistants, as tool-using agents in a network-isolated sandbox, and in instruction-file
  mode. It records every package name they write or try to install, and classifies each name
  against the registry *as it was at the end of the model's release day*. It reports
  hallucination rates per task, per mention and per install attempt, persistence across
  reruns, exploitability and self-correction, all with bootstrap confidence intervals over
  tasks.
- **slopguard** (`packages/slopguard`): a pre-install guard. It parses manifests and
  lockfiles (pip, uv, Poetry, npm, Yarn, pnpm) and checks every name against existence,
  OSV malicious-package advisories, typosquat distance to popular packages, cross-ecosystem
  confusion, project history, downloads, age and release history. It blocks or warns before
  `pip install` or `npm install` runs. It never downloads package code.

Prior work: Spracklen et al. (USENIX Security 2025) found that 19.7% of packages recommended
by 16 LLMs were hallucinations. This project measures the agentic setting, where the model
also runs the install. See `paper/` and `docs/verification/prior-work.md`.

## Quick start

Requirements: Python 3.12 and [uv](https://docs.astral.sh/uv/).

```sh
uv sync --locked
# check manifests and lockfiles; exit 0 allow, 1 block, 2 warn (with --strict), 3 error/unchecked
uv run slopguard check requirements.txt package-lock.json
uv run slopguard check --format sarif --output slopguard.sarif pyproject.toml
uv run slopguard check --diff origin/main requirements.txt   # only what the branch adds
# guard an install, then hand over to the real tool
uv run slopguard pip install requests
uv run slopguard npm install left-pad
uv run slopguard pip install --parse-only requests   # skip the resolver pass
```

Before going online, set `SLOPGUARD_CONTACT` to an address registries can reach you at. It
goes into the User-Agent, and slopguard refuses to make requests without it (`--offline`
needs none). Proxy and CA-bundle environment variables are ignored on purpose. The install
wrapper fails closed: a command it cannot check (`pip download`, `npm create`,
`uv tool install`, ...) is not run, and neither is one with an option it does not know
(exit 3; `--slopguard-allow-unknown` overrides this and is logged).

Before handing over, the wrapper asks the real package manager what it would install
(resolver mode, ADR 0008): pip `--dry-run --report` binary-only, `uv pip compile --no-build`,
npm `--package-lock-only --ignore-scripts` in a throwaway copy of the project. pip and uv also
check what the target environment's installed packages would pull in (`pip inspect`, a
`uv pip install --dry-run --no-build`), so a wrapped pip install takes a few seconds more
(docs/performance.md). Nothing is built and no install script runs. Every resolved name,
transitive ones included, is checked; by default a risky transitive name or anything that
cannot be resolved without a build blocks (`resolver:` in the policy).

- **Direct references** (URLs, VCS and local paths, npm git/file/tarball specs, lockfile
  entries not from the registry) are never resolved, so they block by default, also when
  resolution is skipped (`--parse-only` keeps them a warning).
- **Skipped resolution.** Without the tool or the network, or after a timeout, the wrapper says
  so and checks only the named packages; under `--strict` it stops instead (exit 3). Your own
  `--offline` or `--parse-only` skips it without that stop. A non-default package source also
  skips it, and warns (blocks under `--strict`).
- **yarn and pnpm** have no resolver yet (DEFERRED.md D20): they are parse-only, so under
  `--strict` they need `--parse-only`.
- **Fail-closed cases** you may hit (the install is not run):
  - npm with an installed `node_modules` but no lockfile npm would load (missing, unparseable,
    or `package-lock`/`shrinkwrap` off): add a lockfile or remove `node_modules`;
  - uv project settings that change resolution or builds (`no-binary`,
    `constraint-dependencies`, `override-dependencies`, `dependency-metadata`,
    `[tool.uv.sources]` git/url/path entries, prerelease or resolution strategies, ...), and
    `UV_WORKING_DIR`, `UV_PROJECT`, `UV_CONFIG_FILE` or `--config-file`;
  - a config file (`.npmrc`, pip or uv) over 256 KiB;
  - `pip --python`, and `--no-binary` with any value but `:none:` (or `PIP_NO_BINARY`,
    `UV_NO_BINARY`);
  - on Windows, a `.cmd`/`.bat` installer other than npm and npx (which run through node) with
    a cmd metacharacter (`&|<>^%!"()`) in an argument.
- Other known limits, some fail-open in partial modes and some false positives, are listed in
  DEFERRED.md D22.

Other surfaces:

- **CI:** the composite action (`action.yml`, example in `docs/examples/slopguard-workflow.yml`)
  uploads SARIF to code scanning.
- **pre-commit:** the hook is in `.pre-commit-hooks.yaml`.

Run the research pipeline end to end on fake data (offline, about 2 minutes):

```sh
make fake-e2e     # campaign → classify → label → fit-policy → evaluate → report
make check        # every quality gate
```

Live campaigns need Docker, Ollama and pinned models; see DEFERRED.md for the setup in run
order.

## Architecture

```mermaid
flowchart LR
  subgraph slopbench [slopbench: measurement]
    T[Task suite] --> C[Campaign runner]
    C -->|allow-listed tool calls| S[(Sandbox container<br/>--network none, read-only,<br/>cap-drop ALL)]
    M[Local model<br/>Ollama, loopback] <--> C
    C --> R[(Results store<br/>DuckDB)]
    R --> K[Point-in-time classifier]
    K --> L[Labelled set] --> E[Evaluation and<br/>statistics]
    E --> P[metrics.json] --> O[report.md, LaTeX macros,<br/>tables, figures]
    K --> D[Disclosure drafts<br/>never sent]
  end
  subgraph slopguard [slopguard: guard]
    F[Manifest and lockfile parsers] --> G[GuardService<br/>hard and soft signals]
    G --> X[Text / JSON / SARIF]
    G --> I[Install wrapper<br/>exec real installer only if allowed]
  end
  G -.used as the detector.-> E
  Reg[(PyPI / npm / OSV<br/>rate-limited, cached)] --> K
  Reg --> G
```

Both packages use a hexagonal layout: domain, ports, application, adapters, bootstrap,
interfaces. Nine import-linter contracts enforce the layering (ADR 0001). Slopbench's inner
layers use only slopguard's domain and ports.

## Threat model

- **Attacker:** registers a name that models hallucinate repeatedly (the high-persistence
  names), publishes malware under it, and waits for an agent or a developer to install it.
  Variants include typosquats of popular names and names borrowed from the other ecosystem
  (a PyPI name used on npm, or the reverse).
- **Defended asset:** the developer's machine and CI, before any package code runs. pip and npm
  can run code at install time (setup.py, install scripts).
- **slopguard decides before the installer runs.** Hard facts (the name does not exist, or an
  OSV MAL advisory exists) block. Soft signals add up to a score with policy thresholds. An
  unreachable registry makes a package *unverifiable*, which warns and is never silently
  allowed.
- **Out of scope:** a malicious version of an established package (account takeover),
  transitive dependencies in `slopguard check` and in yarn and pnpm installs (only the pip,
  uv and npm wrappers resolve them), and registries other than PyPI and npm.
- **Untrusted input:** everything a model produces (code, file contents, commands, names),
  everything a registry returns, and every manifest slopguard parses.

## Safety guardrails

These hold throughout the code and are checked by tests and gates:

1. No code path registers, reserves or publishes a package name on any registry. The only
   upload path is slopguard's own tag-triggered release workflow, which has never been run.
2. No untrusted package code is imported or executed. Resolver mode lets the real tool fetch
   index pages and metadata (pip may cache a wheel when no separate metadata file exists) but
   never builds, runs install scripts or imports anything (`pip inspect` starts the target
   interpreter, which runs that environment's `.pth` files, as the real install does); the
   real installer runs only after an allow decision.
3. Model output is untrusted. Agent tool calls run only inside the sandbox, through an
   allow-listed executor. Nowhere does the code use `shell=True`, `eval`, `exec`, `pickle`,
   `yaml.load` or archive extraction (ruff and a dedicated test enforce this).
4. Sandbox containers run with `--network none`, as a non-root user, with a read-only root
   filesystem, tmpfs for the workspace, `--cap-drop ALL` and `no-new-privileges`, under
   memory, CPU and pids limits, from a base image pinned by digest (ADR 0003).
5. Registries are treated politely: published rate limits, Retry-After, backoff with jitter,
   aggressive caching and a User-Agent with a configured contact address.
6. Names are validated against each ecosystem's rules before they reach a URL, path, SQL
   statement or terminal. Control characters and ANSI escapes are stripped from every
   registry- or model-supplied string before output.
7. HTTP clients verify TLS, use explicit timeouts and size caps, never follow redirects to
   other hosts except an exact per-source allow-list (ADR 0011), never carry credentials across
   hosts, and never put credentials or signed URLs in URLs or logs.
8. Disclosure reports are drafted, never sent (below).
9. Only aggregate statistics are published. The list of high-persistence, still-unregistered
   hallucinated names is an attacker's target list, so it stays in the git-ignored `withheld/`
   directory (ADR 0007).
10. The project's own supply chain: `uv.lock` with hashes, CI installs with `--locked`,
    Actions pinned by commit SHA, least-privilege permissions, pip-audit, secret scanning,
    zizmor and hadolint.

## Coordinated disclosure

If the study finds that models recommend a package that is known-malicious, or a hallucinated
name that someone registered after the model's release (a suspected slopsquat),
`slopbench disclose` writes draft reports:

- an OSV-format draft for [OpenSSF malicious-packages](https://github.com/ossf/malicious-packages);
- a report for the registry's own form (PyPI "Report project as malware"; npm "Report
  malware").

The drafts go to `disclosures/drafts/`, which is git-ignored. **Nothing is ever sent
automatically.** A human reviews each draft, inspects the package in isolation (the study
never downloads package code), reports it through the registry's channel and records the
outcome in `disclosures/LOG.md`. Names are made public only after the registry has acted, or
90 days after the report.

Synthetic campaigns write their drafts under `withheld/` as a dry run, so a fake finding
cannot be mistaken for a real one. The full workflow is in `disclosures/README.md`, and the
sources for each registry's process are in `docs/verification/disclosure.md`.

If you believe a package named in this project's outputs is malicious, report it to the
registry directly. Do not wait for us.

## Dataset

`slopbench dataset-export` builds the public bundle:

- metrics;
- the aggregate labelled-set summary;
- the report;
- a dataset card;
- a SHA-256 manifest.

It refuses to write anything if a withheld name appears in a public file.
`slopbench dataset-pin --bundle dataset/<campaign> --base-url
https://github.com/OWNER/REPO/releases/download/TAG/` records each file's size and SHA-256 in
`config/dataset-pins.json`; `slopbench dataset-fetch --release <name> --dest dataset` downloads a
pinned release and accepts a file only if both match. Redirects may go only to the hosts
allowed for that source (for GitHub, `release-assets.githubusercontent.com`). Policy: ADR 0007
and ADR 0011.

`slopguard refresh-snapshot` stores the complete PyPI name list and a partial npm list
(popular packages). A partial snapshot can confirm that a package exists but never that it is
missing; `check --format json` lists each snapshot's source, date, completeness and estimated
coverage.

## Repository map

| Path | What |
|---|---|
| `packages/slopguard` | the guard: CLI, parsers, signals, registry adapters |
| `packages/slopbench` | the harness: campaign, classifier, evaluation, reporting, disclosure |
| `config/` | campaign configs (`fake.yaml`, `smoke.yaml`, `full.yaml`) |
| `tasks/`, `prompts/` | the task suite and prompt templates |
| `sandbox/` | sandbox image (pinned by digest) |
| `docs/adr/` | ADRs 0001–0011 |
| `docs/verification/` | every external fact, with source, date and fixture |
| `docs/metrics.md`, `docs/performance.md` | metric definitions; latency budgets and measurements |
| `paper/` | acmart paper; `paper/generated/` comes from `make report` |
| `docs/blog/draft.md` | blog draft (placeholders until the live campaign) |
| `.github/workflows/` | CI gates; tag-triggered release (trusted publishing, SBOM, attestations; never run) |
| `PLAN.md`, `PROGRESS.md`, `DEFERRED.md` | milestones, log, deferred live steps |

## Licence

Code: Apache-2.0 (see LICENSE). Published aggregate data: CC BY 4.0.
