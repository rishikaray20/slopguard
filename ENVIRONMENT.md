# Build environment (detected 2026-12-17, M0)

| Item | Observed | Consequence |
|---|---|---|
| OS | Windows 11 Home Single Language 10.0.26300 (Git Bash + PowerShell 5.1) | Paths and `os.execvp` semantics differ from POSIX; see ADR 0001. |
| CPU | AMD Ryzen 7 7840HS, 16 logical cores | Fine for unit tests and benchmarks. |
| RAM | 15.3 GiB | Local models must be ≤ ~8B parameters at Q4 (≈5 GiB) to leave headroom. |
| Disk | C: 953 GiB, 147 GiB free | Sufficient for models and DuckDB results. |
| System Python | 3.14.3 (plus 3.15.2 via `py`) | Not used for the build. |
| Python 3.12 | Not installed system-wide; **uv-managed CPython 3.12.16** installed at user level (`uv python install 3.12`) | Build and tests use 3.12.16. |
| uv | Not present initially; **uv 0.13.16** installed with `pip install --user uv` (user scope, not system-level) | `C:\Users\rishika\AppData\Roaming\Python\Python314\Scripts` must be on PATH. |
| git | 2.51.0.windows.1 | Repo-local identity configured. |
| Docker | CLI 28.4.0 present; **daemon not running** (`//./pipe/docker_engine` missing; Docker Desktop installed but not started) | `--network none` could not be tested. Sandbox built and statically checked; live Docker E2E deferred (DEFERRED.md D2). |
| Node / npm | Node v24.14.0, npm 11.9.0 | jscpd can run locally via `npx`. The sandbox never uses the host npm. |
| Ollama | **Not installed** | Live campaign deferred (DEFERRED.md D3–D5). All agent tests use `FakeAgent`. |
| Network | pypi.org 200, registry.npmjs.org 200, api.npmjs.org 200, api.osv.dev reachable (405 on GET, POST-only as documented) | §3 verification probes run live and stored as fixtures. |
