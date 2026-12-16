# Verification: latest tool versions (PyPI / npm)

- Verified on: 2026-12-17 (local date; fetched 2026-12-16 ~18:20 UTC)
- Method: `GET https://pypi.org/pypi/<name>/json` -> `info.version`, `info.requires_python`, plus the earliest `upload_time_iso_8601` of that version's files. npm: `GET https://registry.npmjs.org/jscpd` -> `dist-tags.latest`.
- Fixtures: `fixtures/tool-versions/pypi_summary.jsonl` (one line per package), `npm_jscpd.json`, `wheels_py312.jsonl` (cp312 wheel spot-check). The full PyPI JSON dumps (~43 MB) were not kept.

## Results

| Package (PyPI) | Latest | Uploaded (UTC) | requires_python | Excludes 3.12? |
|---|---|---|---|---|
| ruff | 0.17.7 | 2026-12-10 | >=3.7 | no |
| mypy | 2.5.0 | 2026-12-16 | >=3.10 | no |
| pytest | 9.2.0 | 2026-10-27 | >=3.10 | no |
| pytest-cov | 7.1.0 | 2026-03-21 | >=3.9 | no |
| pytest-benchmark | 5.3.1 | 2026-11-01 | >=3.10 | no |
| hypothesis | 6.177.0 | 2026-12-16 | >=3.11 | no |
| respx | 0.23.1 | 2026-04-08 | >=3.8 | no |
| httpx | 0.29.0 | 2026-11-26 | >=3.10 | no |
| h2 | 4.4.1 | 2026-08-03 | >=3.10 | no |
| rapidfuzz (PyPI name `RapidFuzz`) | 3.14.7 | 2026-12-01 | >=3.11 | no |
| pydantic | 2.14.4 | 2026-11-19 | >=3.10 | no |
| pyyaml (PyPI name `PyYAML`) | 6.0.5 | 2026-12-15 | >=3.10 | no |
| packaging | 26.4 | 2026-11-23 | >=3.10 | no |
| types-PyYAML | 6.0.12.20261216 | 2026-12-16 | >=3.10 | no |
| import-linter | 2.17 | 2026-11-18 | >=3.11 | no |
| vulture | 2.16 | 2026-03-25 | >=3.9 | no |
| deptry | 0.25.1 | 2026-03-18 | >=3.10 | no |
| xenon | 0.9.3 | **2024-10-21** | (unset) | no (classifiers list up to 3.12; pure-python wheel) |
| pip-audit | 2.10.1 | 2026-06-10 | >=3.10 | no |
| detect-secrets | 1.5.0 | **2024-05-06** | (unset) | no (py3-none-any wheel; no 3.x classifiers) |
| zizmor | 1.33.1 | 2026-11-22 | >=3.11 | no (Rust binary wheels, `py3-none`) |
| duckdb | 2.0.1 | 2026-11-20 | >=3.11.0 | no (`cp312-abi3` wheels) |
| numpy | 2.5.5 | 2026-11-15 | **>=3.12** | no, but 3.12 is now the **minimum**: 3.11 is excluded |
| scipy | 1.18.1 | 2026-08-21 | **>=3.12** | no, 3.12 is the minimum |
| jinja2 (PyPI name `Jinja2`) | 3.1.6 | 2025-03-05 | >=3.7 | no |
| pre-commit | 4.7.0 | 2026-10-12 | >=3.11 | no |
| cyclonedx-bom | 9.0.2 | 2026-12-01 | <4,>=3.9 | no |

| Package (npm) | latest | Published | engines | Other dist-tags |
|---|---|---|---|---|
| jscpd | **5.4.3** | 2026-11-08T06:53:40Z | node >=18 | `latest-4: 4.3.0`, `rc: 4.0.0`, `canary: 3.3.0-alpha.8`, `prerelease: 1.0.0-rc.6` |

cp312 wheel spot-check (`wheels_py312.jsonl`): numpy, scipy, duckdb, rapidfuzz, pyyaml, mypy, ruff and zizmor all ship manylinux x86_64 and win_amd64 wheels usable on CPython 3.12. xenon and detect-secrets are pure-python.

## Verdicts

- All versions above: VERIFIED as PyPI/npm "latest" on 2026-12-16 UTC.
- No package's `requires_python` excludes 3.12: VERIFIED. numpy 2.5.5 and scipy 1.18.1 *require* >=3.12, so a 3.12 floor in `pyproject.toml` is compatible, but anything lower would be rejected.
- Staleness flags (informational): `xenon` last released 2024-10; `detect-secrets` last released 2024-05. They are still the latest versions, but maintenance is slow. Consider `ruff`'s `C901`/radon directly instead of xenon if that becomes a concern.
- `types-PyYAML` uses a typeshed date-stamped version (`6.0.12.20261216`). I did not verify how well these stubs match PyYAML 6.0.5.

## uv (pinned in CI, the action and the release workflow)

- `uv --version` on the build host, 2026-12-17: `uv 0.13.16 (8787597ab 2026-12-15 x86_64-pc-windows-msvc)`. All gates, locks and builds in this repository were produced with it. The workflows pin it through setup-uv's `version` input. That input is documented in the pinned action.yml: "The version of uv to install, e.g., `0.5.0`, `latest`, or `latest-known`" (fixture `fixtures/github-actions/setup-uv-action-36300bab.yml`). VERIFIED.
- Build backend: `uv_build==0.13.17`, hash-pinned in `tools/release/build-constraints.txt` (resolved 2026-12-17 from PyPI by `uv pip compile --generate-hashes`). A local `uv build --require-hashes` with these constraints succeeded. VERIFIED.
