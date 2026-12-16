# Progress log (resume from here)

## How to resume
1. `export PATH="/c/Users/rishika/AppData/Roaming/Python/Python314/Scripts:$PATH"` (Git Bash) so `uv` is found.
2. Read PLAN.md (milestone status) and the newest entry below.
3. `make check` runs every gate; `make test` runs tests.

## Log
### M0 — environment and plan (2026-12-17)
- Detected environment (ENVIRONMENT.md). Docker daemon not running, Ollama absent, Node present, network available.
- Installed uv at user scope and a uv-managed CPython 3.12.16.
- External-fact verification (§3) delegated to two agents writing docs/verification/.
- Next: M1 scaffold.

### M1-M5 (2026-12-17)
- M1: uv workspace, gates in `tools/gates.py` (make is absent on this host; the Makefile delegates to it), CI with SHA-pinned actions (`.github/workflows/ci.yml`).
- M2: domain model for both packages (names, ecosystems, risk, policy, verdicts, experiment, observations).
- M3/M4: polite HttpFetcher, CachedDocumentSource + DocumentRegistry (PyPI JSON API, npm full packument), SQLite cache/snapshot/popularity, OSV MAL feed, npm bulk downloads, rapidfuzz similarity; in-memory fakes pass the same contract tests.
- M5: parsers (pip/uv/npm/npx/yarn/pnpm, manifests, lockfiles), shim + host-resolved oracle (ADR 0003), Dockerfile, docker run flags; the Docker E2E test is skipped locally (D2).
- Decisions: CLI uses indexed SQLite lookups instead of loading 969k names (ADR 0002); npm snapshot is partial (ADR 0004); `adapters/http` and `adapters/parsing` are the only shared adapter toolkits (ADR 0001).
- Lesson: the file-writing tool turns `\uXXXX` escapes into literal characters, so write code points or `\N{...}` names instead.
- Next: M6 task bank and prompts.
