# ADR 0002 — Storage

Status: accepted (2026-12-17)

## Context
The guard needs fast point lookups on every run (cache, name snapshot, popularity). The research harness needs append-only analytical storage it can query with SQL. Nothing may be pickled (section 2.3).

## Decision
- **Guard: SQLite (stdlib)** in WAL mode, `synchronous=NORMAL`, `busy_timeout=5000`.
  - `metadata(namespace, key, found, payload, etag, fetched_at, expires_at)` is the cache. Every row records its fetch time. Payloads are compact JSON summaries written by the adapter that owns the namespace, never raw registry bytes.
  - `names(ecosystem, name)` plus `snapshots(...)` hold the registry name snapshot (ADR 0004).
  - `popularity(ecosystem, name, rank, downloads, period)` holds the popularity lists.
- **Deviation from "load the snapshot into an in-memory set" on the CLI path.** The PyPI snapshot has about 969k names. Loading it into a set on every CLI start would break the 300 ms cold-start budget. The CLI therefore does indexed primary-key lookups (`WITHOUT ROWID`, O(log n), microseconds each), and `SqliteNameSnapshot.preload()` loads an in-memory frozenset for bulk work (campaign, classifier, evaluation). Both paths sit behind the same `KnownNames` port and pass the same contract tests.
- **Research results: DuckDB** (slopbench only). Append-only raw tables (`runs`, `mentions`, `install_attempts`, `verdicts`) feed derived SQL views for analysis.
- Serialisation is explicit JSON with versioned codecs (`history_codec.FORMAT_VERSION`).

## Consequences
- The shipped tool has no DuckDB dependency.
- Each cache entry is checked for freshness on read. Stale entries are revalidated with their ETag, so `max-age` respects registry caching.
