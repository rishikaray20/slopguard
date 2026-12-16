# ADR 0006: Guard evaluation pipeline

- Status: accepted
- Date: 2026-12-17

## Context

The guard runs before every install. It has to be fast (section 5: warm check of 50 dependencies in
under 50 ms p95), economical (at most one request per unique name per TTL), and correct when sources
fail. The research harness also needs every signal computed, to fit weights and run ablations.

## Decision

1. **Eight signals, one class each**, registered explicitly in `slopguard.bootstrap.guard` (no
   decorators or plugin magic). Adding a signal means adding a class and one registry line.
   - Hard facts: `existence`, `known_malicious`. These force a decision through `FailureModes`
     (not found → block, malicious → block, registry unreachable → warn) and are never skipped
     while a package is undecided.
   - Soft signals, cheapest first: `typosquat`, `cross_ecosystem`, `lockfile_history` (local
     indexes), then `downloads`, `age`, `release_history` (network, cached).
2. **One batch per signal** over every package still undecided. Network signals batch (OSV
   `querybatch`, npm bulk downloads), and the age and history signals share one history lookup per
   name (`MemoHistory`).
3. **Lazy evaluation with short-circuit (runtime mode).** A forced block stops everything for that
   package. Otherwise `ScoreAccumulator` keeps the exact interval of reachable final scores and stops
   once both ends map to the same decision. The bounds use `math.fsum` (exactly rounded and
   order-independent), so they agree bit for bit with the final `RiskScore`. A hypothesis property
   test checks that runtime and exhaustive modes always decide the same. That test found and
   motivated this fix: float cancellation in an earlier subtraction-based accumulator.
4. **Exhaustive mode** computes every signal for every package. The research evaluation and weight
   fitting use it.
5. **Unavailable is not a score.** A failing source yields `UNAVAILABLE` results that add nothing
   to the score (the policy's `on_unavailable` applies only to the existence check). An unreachable
   registry therefore warns and never blocks.
6. **The guard is a port** (`slopguard.ports.guard.PackageAssessor`), so the research harness depends
   only on slopguard's domain and ports (import-linter contract).
7. **Lazy HTTP client.** The shared client, with HTTP/2 and verified TLS, is created on the first
   request. A fully cached check never loads the CA bundle (that saved about 18 ms per invocation on
   this host).

## Consequences

- Policy weights must name registered soft signals: unknown names are rejected when the guard is
  built, so a typo cannot silently dilute scores.
- Weights must be non-negative, which keeps the short-circuit bound valid (ADR 0009).
