# ADR 0001 — Architecture and workspace

Status: accepted (2026-12-17)

## Context
Slopguard is two things: a lean, installable pre-install guard and a research harness that measures package hallucination in coding agents. The harness must reuse the guard's domain logic (name normalisation, registry lookups, risk signals) without copying it, and the guard must not drag research-only dependencies (DuckDB, SciPy, NumPy) into users' environments.

## Decision
- One git repository, one **uv workspace**, two packages under `packages/`, both using the `src` layout and Python 3.12:
  - `slopguard`: the shipped tool. Runtime dependencies: httpx[http2], rapidfuzz, pydantic, PyYAML (only `safe_load`), packaging.
  - `slopbench`: the research harness. Depends on `slopguard` and imports its domain, ports and adapters. DuckDB, NumPy, SciPy and Jinja2 live only here.
- **Hexagonal layering** in each package: `domain` → `ports` → `application` → `adapters` → `bootstrap` → `interfaces`.
  - `domain`: stdlib only. Frozen dataclasses with invariants. Version specifiers are kept verbatim in the domain; semantic parsing through `packaging` happens in `adapters/parsing`, because the domain may not import third-party code.
  - `ports`: `typing.Protocol` classes, small and role-specific (ISP).
  - `application`: use cases; depends on domain and ports only.
  - `adapters`: implement ports; adapters never import other adapter modules (two shared toolkits are explicit import-linter exceptions: `adapters/http` for polite HTTP, caching and payload models, and `adapters/parsing` for PEP 508, npm-spec and argv parsing; they depend on no other adapter).
  - `bootstrap`: one composition root per entry point; constructor injection only.
  - `interfaces`: CLI, shim and other entry points; they call bootstrap.
- Layer rules are enforced by **import-linter** contracts in CI.
- Extension points (ecosystems, risk signals, models, feeds, agent modes) are classes listed in explicit registries (plain dicts built in bootstrap). No plugin hooks, entry-point discovery, decorators or implicit callbacks.

## Consequences
- Adding an ecosystem or a signal adds a class and one registry line; scorer and campaign code are untouched (OCP).
- Windows is the build host. `os.execvp` on Windows spawns a child and exits rather than replacing the process; the CLI wrappers document this and still pass the original argv unchanged.
- slopbench can never be installed without slopguard; slopguard never imports slopbench (enforced by import-linter).
