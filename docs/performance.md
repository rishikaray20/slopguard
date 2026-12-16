# Performance (section 5)

Host: AMD Ryzen 7 7840HS, Windows 11, CPython 3.12.16 (ENVIRONMENT.md). Numbers below are from
`uv run pytest -m benchmark_gate -s packages/slopguard/tests/benchmarks` on 2026-12-17.

| Target | Budget | Measured | How |
|---|---|---|---|
| Guard check, 50 dependencies, warm cache | p95 < 50 ms | p50 12.7 ms, p95 17.6 ms | Real PyPI adapter, SQLite cache and OSV feed over recorded fixtures; a new guard per run, as each CLI invocation builds one |
| Requests per unique (ecosystem, name) per TTL | ≤ 1 | 1 PyPI document per name; 1 OSV batch for all 50 names; 0 requests on warm runs | Same benchmark asserts respx call counts |
| CLI cold start | < 300 ms | see M10 entry | Lazy imports |

## What made the difference

| Change | Effect on warm p95 |
|---|---|
| Baseline | 55.1 ms (over budget) |
| `sanitize_line` fast path for printable ASCII (C-level `isascii`/`isprintable` instead of a per-character loop; about 700 reasons per check) | |
| Lazy HTTP client: no CA-bundle load when everything is cached (about 18 ms) | 17.6 ms combined |

Profiling: `cProfile` over 20 warm runs. The two items above were about 70% of the time.

## Other choices

- Offline-first: a registry snapshot answers "exists" locally; "absent" is always confirmed online.
- Cost-ordered lazy evaluation with short-circuit (ADR 0006); exhaustive mode only for research.
- SQLite in WAL mode for the guard cache; DuckDB only in the research harness; no pickle anywhere.
- rapidfuzz look-alike search within a ±2 length band, with `score_cutoff`.
- The fake campaign (1,440 runs) takes about 90 s, mostly one DuckDB transaction per run, which keeps
  it resumable. Batching commits is a possible refinement.
