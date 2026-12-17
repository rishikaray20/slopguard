# Performance (section 5)

Host: AMD Ryzen 7 7840HS, Windows 11, CPython 3.12.16 (ENVIRONMENT.md). Numbers below are from
`uv run pytest -m benchmark_gate -s packages/slopguard/tests/benchmarks` on 2026-12-17.

| Target | Budget | Measured | How |
|---|---|---|---|
| Guard check, 50 dependencies, warm cache | p95 < 50 ms | p50 12.7 ms, p95 17.6 ms | Real PyPI adapter, SQLite cache and OSV feed over recorded fixtures; a new guard per run, as each CLI invocation builds one |
| Requests per unique (ecosystem, name) per TTL | ≤ 1 | 1 PyPI document per name; 1 OSV batch for all 50 names; 0 requests on warm runs | Same benchmark asserts respx call counts |
| CLI cold start (`--version`, `check --help`; fresh process, interpreter included) | < 300 ms | median 241 ms and 245 ms; a bare `python -c pass` takes about 95 ms on this host | `tests/benchmarks/test_cli_startup.py`, 7 runs each |

## Resolver mode (install wrappers only, R2)

Resolver mode runs the real package manager, so it is measured separately and has no gate
budget: it is network-bound and only the install wrappers use it (`check` stays offline-first
and is unchanged). `uv run python tools/bench_resolvers.py 5` on 2026-12-17, same host, warm
tool caches, empty temporary project (pip and uv rows re-measured after bypass review round 2;
the same run of the code before it gave 2,576 ms and 81 ms):

| Command | Dependencies found | Median | Max | What runs |
|---|---|---|---|---|
| `pip install requests` | 4 | 4,590 ms | 4,770 ms | `pip config list`, `pip install --dry-run --report -`, then `pip inspect` of the target environment (pip 26.3.1 from the repo venv; most of the time is three pip start-ups and the index round trips; `pip inspect` of the repo venv's ~90 distributions adds about 2 s, ADR 0008 amendment 4) |
| `uv pip install anyio` | 2 | 152 ms | 169 ms | `uv pip compile --no-build` on stdin, then `uv pip install --dry-run --no-build` in the target environment (amendment 4) |
| `npm install express@4` | 66 | 2,794 ms | 3,029 ms | `npm config ls --json`, then `npm install --package-lock-only` in a throwaway copy |

These times are on top of the parse-and-check path, and every dependency found is then checked
like a named package (one registry document per new name per cache TTL). `--parse-only` and
`--offline` skip resolver mode.

## What made the difference

| Change | Effect on warm p95 |
|---|---|
| Baseline | 55.1 ms (over budget) |
| `sanitize_line` fast path for printable ASCII (C-level `isascii`/`isprintable` instead of a per-character loop; about 700 reasons per check) | |
| Lazy HTTP client: no CA-bundle load when everything is cached (about 18 ms) | 17.6 ms combined |

Profiling: `cProfile` over 20 warm runs. The two items above were about 70% of the time.

## CLI start-up

Importing `asyncio` cost about 180 ms and `importlib.metadata` about 70 ms on this Windows host.
Both are now imported only when needed: `asyncio` when a check actually runs, and the version
comes from `slopguard.__version__` (a test keeps it equal to the package metadata). The entry
module loads no runtime dependencies (no httpx, pydantic, yaml, rapidfuzz or sqlite3); a unit
test asserts this so regressions fail fast, not just the timing gate.

## Other choices

- Offline-first: a registry snapshot answers "exists" locally; "absent" is always confirmed online.
- Cost-ordered lazy evaluation with short-circuit (ADR 0006); exhaustive mode only for research.
- SQLite in WAL mode for the guard cache; DuckDB only in the research harness; no pickle anywhere.
- rapidfuzz look-alike search within a ±2 length band, with `score_cutoff`.
- The fake campaign (1,440 runs) takes about 90 s, mostly one DuckDB transaction per run, which keeps
  it resumable. Batching commits is a possible refinement.
