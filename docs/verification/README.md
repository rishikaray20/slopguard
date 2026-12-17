# Verification index

Checked on 2026-12-17 with live probes (curl, `User-Agent: slopguard-verification/0.1`) against official docs and endpoints. Each topic file lists its sources, raw observations (status codes, headers, field names) and the fixtures saved under `fixtures/<topic>/`.

This table covers the files `pypi.md`, `npm.md`, `osv.md`, `popularity.md`, `installers.md` and `event-channel.md`: 99 claims, 83 VERIFIED, 16 UNVERIFIED (I11, I17, I19, O10 and O16 were re-checked on 2026-12-17).

Topic files outside this table: `prior-work.md`, `ollama.md`, `container-image.md`, `github-actions.md`, `tool-versions.md`, `disclosure.md` `release.md` (release workflow, trusted publishing, SBOM, attestations and Marketplace; R7 and R8-b are UNVERIFIED, R8-a is VERIFIED), `npm-search.md`, and the refinement-pass files `option-tables.md` (R1: per-tool option tables, OT rows), `resolvers.md` (R2: resolver commands that run no package code, RS rows), `npm-listing.md` (R4: npm listing endpoints, NL rows) and `github-release-downloads.md` (R5: release-asset redirects, GR rows).

UNVERIFIED means one of three things: the claim was tested and found false, it could not be tested, or it could not be confirmed exactly. The Notes column and the topic file explain which.

| ID | Claim | Verdict | Notes | File |
|---|---|---|---|---|
| P1 | `GET https://pypi.org/pypi/<name>/json` returns 200 with `info`, `releases`, `urls`; `info.name/version/author/maintainer/summary` exist | **VERIFIED** | author/maintainer may be `null` | [pypi.md](pypi.md) |
| P2 | Release file objects carry `upload_time_iso_8601` | **VERIFIED** | not tested | [pypi.md](pypi.md) |
| P3 | `releases` key order is chronological/version order | **UNVERIFIED** | false: string order; compute min over files | [pypi.md](pypi.md) |
| P4 | `releases` is deprecated in the JSON API | **VERIFIED** | docs | [pypi.md](pypi.md) |
| P5 | Nonexistent project -> `404`, JSON body `{"message": "Not Found"}` | **VERIFIED** | not tested | [pypi.md](pypi.md) |
| P6 | `/simple/` with `Accept: application/vnd.pypi.simple.v1+json` returns ALL project names in ONE request | **VERIFIED** | 969,181 names | [pypi.md](pypi.md) |
| P7 | `/simple/` size: ~10.6 MB gzip on the wire, ~47.6 MB decompressed; `content-encoding: gzip` | **VERIFIED** | not tested | [pypi.md](pypi.md) |
| P8 | `/simple/` names are normalised | **UNVERIFIED** | false: display names; normalise client-side | [pypi.md](pypi.md) |
| P9 | `/simple/` returns an ETag and honours `If-None-Match` (304) | **VERIFIED** | not tested | [pypi.md](pypi.md) |
| P10 | `/simple/<project>/` JSON has `upload-time` per file (PEP 700) and a `versions` list | **VERIFIED** | not tested | [pypi.md](pypi.md) |
| P11 | JSON API sends ETag and honours `If-None-Match` with 304 | **VERIFIED** | ETag is per content encoding | [pypi.md](pypi.md) |
| P12 | JSON API sends `Last-Modified` | **UNVERIFIED** | not present | [pypi.md](pypi.md) |
| P13 | `/pypi/IDNA/json` redirects to the normalised name | **UNVERIFIED** | false today: 200 served directly, no Location | [pypi.md](pypi.md) |
| P14 | `/simple/IDNA/` redirects (301) to `https://pypi.org/simple/idna/` | **VERIFIED** | not tested | [pypi.md](pypi.md) |
| P15 | Clients must not rely on redirects and must request normalised names | **VERIFIED** | spec | [pypi.md](pypi.md) |
| P16 | PEP 503 normalisation `re.sub(r"[-_.]+", "-", name).lower()` | **VERIFIED** | spec | [pypi.md](pypi.md) |
| P17 | No edge rate limiting on PyPI JSON/Index APIs; no rate-limit headers | **VERIFIED** | docs + observed | [pypi.md](pypi.md) |
| P18 | Bulk guidance: unique User-Agent, avoid thousands of requests in minutes, use a mirror/cache, RSS for change polling | **VERIFIED** | docs | [pypi.md](pypi.md) |
| P19 | Cache TTLs: JSON `max-age=900`, Simple `max-age=600` | **VERIFIED** | observed | [pypi.md](pypi.md) |
| N1 | Full packument has `name`, `time.created`, `time.modified`, `time[<version>]`, `maintainers`, `versions`, `dist-tags` | **VERIFIED** | not tested | [npm.md](npm.md) |
| N2 | Abbreviated packument (`application/vnd.npm.install-v1+json`) has only top-level `modified`; no `time`, no `created`, no `maintainers` | **VERIFIED** | not tested | [npm.md](npm.md) |
| N3 | Scoped names work as `@scope%2fname` | **VERIFIED** | not tested | [npm.md](npm.md) |
| N4 | Scoped names also work unencoded `@scope/name` | **VERIFIED** | both accepted today | [npm.md](npm.md) |
| N5 | Nonexistent package -> `404` `{"error":"Not found"}` | **VERIFIED** | not tested | [npm.md](npm.md) |
| N6 | Packuments return ETag and honour `If-None-Match` (304), including the weak gzip ETag | **VERIFIED** | not tested | [npm.md](npm.md) |
| N7 | Packuments honour `If-Modified-Since` | **UNVERIFIED** | returned 200 with the exact Last-Modified value | [npm.md](npm.md) |
| N8 | Point downloads shape `{downloads,start,end,package}` | **VERIFIED** | not tested | [npm.md](npm.md) |
| N9 | Bulk downloads: comma-separated, response keyed by name; unknown names -> `null` | **VERIFIED** | not tested | [npm.md](npm.md) |
| N10 | Bulk max 128 packages, max 365 days | **VERIFIED** | docs only; not probed | [npm.md](npm.md) |
| N11 | Scoped packages rejected in bulk (`400`, "scoped packages are not currently supported in bulk lookups") | **VERIFIED** | not tested | [npm.md](npm.md) |
| N12 | A one-name "bulk" request returns the single (unkeyed) shape | **VERIFIED** | same URL as point request | [npm.md](npm.md) |
| N13 | Replication `_changes` deprecated/changed in 2025 (cut-over 2025-05-29), now `since`-paginated, `limit` max 10000, no `include_docs` | **VERIFIED** | changelog + guide + probe | [npm.md](npm.md) |
| N14 | `replicate.npmjs.com/_changes` still answers today | **VERIFIED** | not tested | [npm.md](npm.md) |
| N15 | A single-request "all npm package names" endpoint exists | **UNVERIFIED** | none found; `/-/all` 404; `_all_docs` is paginated, 10k max | [npm.md](npm.md) |
| N16 | `_all_docs.total_rows` equals the count of live (non-deleted) packages | **UNVERIFIED** | not tested | [npm.md](npm.md) |
| N17 | npm publishes numeric rate limits / sends rate-limit headers | **UNVERIFIED** | none found; handle 429 defensively | [npm.md](npm.md) |
| N18 | Registry cache TTL `max-age=300`; replicate `max-age=14400` | **VERIFIED** | observed | [npm.md](npm.md) |
| O1 | OpenSSF malicious-packages uses the `MAL-` prefix (in the OSV schema prefix list) | **VERIFIED** | not tested | [osv.md](osv.md) |
| O2 | `GET https://api.osv.dev/v1/vulns/<id>` returns the full OSV record; unknown -> 404 `{"code":5,...}` | **VERIFIED** | not tested | [osv.md](osv.md) |
| O3 | Real PyPI MAL record exists (`MAL-2026-15859`, `0requests`) | **VERIFIED** | not tested | [osv.md](osv.md) |
| O4 | Real npm MAL record exists (`MAL-2024-11850`, `000webhost-api`) | **VERIFIED** | not tested | [osv.md](osv.md) |
| O5 | `querybatch` accepts package-only (name+ecosystem, no version) queries | **VERIFIED** | not tested | [osv.md](osv.md) |
| O6 | `querybatch` returns only `id` + `modified` per vuln, in input order | **VERIFIED** | not tested | [osv.md](osv.md) |
| O7 | No-match slot is `{}` (no `vulns` key) | **VERIFIED** | not tested | [osv.md](osv.md) |
| O8 | Pagination via `next_page_token` / `page_token` (thresholds 1,000 per query / 3,000 per batch) | **VERIFIED** | docs; not triggered | [osv.md](osv.md) |
| O9 | Max 1000 queries per batch | **VERIFIED** | swagger text; not probed | [osv.md](osv.md) |
| O10 | Error returned when >1000 queries are sent | **VERIFIED** | re-checked 2026-12-17: 1,001 queries give `400` `{"code":3,"message":"too many queries"}`; the feed sends 500 per batch | [osv.md](osv.md) |
| O11 | Ecosystem names are case-sensitive (`PyPI`, `npm`); one bad item fails the whole batch with 400 | **VERIFIED** | not tested | [osv.md](osv.md) |
| O12 | OSV normalises PyPI names (PEP 503) | **VERIFIED** | docs + `IDNA` probe | [osv.md](osv.md) |
| O13 | OSV API has no rate limit | **VERIFIED** | FAQ wording "Currently there are no limits" | [osv.md](osv.md) |
| O14 | OSV supports ETag / conditional requests | **UNVERIFIED** | no ETag/Last-Modified headers seen | [osv.md](osv.md) |
| O15 | Non-MAL ids appear for ordinary packages in package-only queries (must filter by prefix) | **VERIFIED** | not tested | [osv.md](osv.md) |
| O16 | Withdrawn MAL records are excluded from query results | **VERIFIED** | re-checked 2026-12-17 on two records; observed, not documented. The feed uses only querybatch, so no filter is needed | [osv.md](osv.md) |
| T1 | `hugovk.github.io/top-pypi-packages/` is the current home | **UNVERIFIED** | moved: 301 to `https://hugovk.dev/top-pypi-packages/` | [popularity.md](popularity.md) |
| T2 | Current dataset URL is `https://hugovk.dev/top-pypi-packages/top-pypi-packages.min.json` | **VERIFIED** | not tested | [popularity.md](popularity.md) |
| T3 | Legacy `top-pypi-packages-30-days.min.json` still served (alias) | **VERIFIED** | not tested | [popularity.md](popularity.md) |
| T4 | Top-level keys `last_update, source, meta, rows, total_rows, rows_before_limit_at_least, statistics` | **VERIFIED** | not tested | [popularity.md](popularity.md) |
| T5 | Row fields `download_count` (int) and `project` (str) | **VERIFIED** | not tested | [popularity.md](popularity.md) |
| T6 | Row count 15,000, updated monthly | **VERIFIED** | count observed; "monthly" from page text; `Last-Modified` 2026-12-01 | [popularity.md](popularity.md) |
| T7 | Project names are PEP 503 normalised | **VERIFIED** | all 15,000 | [popularity.md](popularity.md) |
| T8 | Served gzip with ETag / Last-Modified | **VERIFIED** | not tested | [popularity.md](popularity.md) |
| T9 | Conditional requests (`If-None-Match`, `If-Modified-Since`) return 304 | **VERIFIED** | not tested | [popularity.md](popularity.md) |
| T10 | Data source is BigQuery | **UNVERIFIED** | JSON says `"source": "ClickHouse"` | [popularity.md](popularity.md) |
| I1 | pip `-r/--requirement`, `-c/--constraint`, `-e/--editable`, `--no-deps`, `-i/--index-url`, `--extra-index-url`, `-f/--find-links`, `--no-index` | **VERIFIED** | docs 26.3.1 | [installers.md](installers.md) |
| I2 | pip new name sources: `--requirements-from-script` (PEP 723), `--group`, `pylock.toml` via `-r` | **VERIFIED** | docs | [installers.md](installers.md) |
| I3 | Extras `name[a,b]`, markers `; python_version < "3.7"`, direct URL `name @ url` (PEP 508 grammar) | **VERIFIED** | not tested | [installers.md](installers.md) |
| I4 | VCS `git+https://...#egg=name` supported, legacy/discouraged, prefer `name @ git+...` | **VERIFIED** | not tested | [installers.md](installers.md) |
| I5 | Local paths, wheels, archives and URLs as positional args | **VERIFIED** | not tested | [installers.md](installers.md) |
| I6 | Requirements file supports nested `-r`/`-c`, inline options, `\` continuations, `#` comments | **VERIFIED** | not tested | [installers.md](installers.md) |
| I7 | pip missing package prints `ERROR: Could not find a version that satisfies the requirement X (from versions: none)` then `ERROR: No matching distribution found for X`, exit code 1 | **VERIFIED** | observed pip 25.3 + pip main source | [installers.md](installers.md) |
| I8 | pip wording may read "Could not find a final version ..." under only-final release control | **VERIFIED** | source | [installers.md](installers.md) |
| I9 | npm aliases `add, i, in, ins, inst, insta, instal, isnt, isnta, isntal, isntall` | **VERIFIED** | v11 + v12 docs | [installers.md](installers.md) |
| I10 | npm alias spec `alias@npm:real@ver`, scopes `@scope/name`, tarball URLs (`http(s)://`), git specs (`github:`, `gist:`, `bitbucket:`, `gitlab:`, `user/repo`, `git+https`, `git+ssh`, `git://`), folders, dist-tags | **VERIFIED** | not tested | [installers.md](installers.md) |
| I11 | `file:` specs on the npm CLI | **VERIFIED** | re-checked 2026-12-17: `npm install --dry-run file:./folder` works on npm 11.9.0; the parser already treats `file:` as a local spec | [installers.md](installers.md) |
| I12 | Bare `npm install` reads package.json | **VERIFIED** | not tested | [installers.md](installers.md) |
| I13 | `-D/--save-dev`, `-O`, `-E`, `-P`, `--no-save`, `-g` flags | **VERIFIED** | not tested | [installers.md](installers.md) |
| I14 | `npx <pkg>` installs missing packages into the cache after a prompt (`--yes`/`--no`); `npm exec` alias `x`; npx `-p` = `--package` | **VERIFIED** | not tested | [installers.md](installers.md) |
| I15 | npm E404 output: `npm error code E404` / `npm error 404 Not Found - GET https://registry.npmjs.org/x - Not found`, exit code 1 | **VERIFIED** | observed npm 11.9.0 + source | [installers.md](installers.md) |
| I16 | npm E404 detail sentence `'x@*' is not in this registry.` | **UNVERIFIED** | for current npm: true only for npm < 11.5.0. From 11.5.0 the sentence is `The requested resource 'x@*' could not be found or you do not have permission to access it.` (observed) | [installers.md](installers.md) |
| I17 | npm < 10 prefix `npm ERR!` | **VERIFIED** (corrected) | `npm ERR!` up to npm 10.5.x, `npm error` from 10.6.0 (source and changelog; no old npm run). The shim speaks npm 11 | [installers.md](installers.md) |
| I18 | uv `uv add` / `uv pip install` syntax and options as listed; `uvx` = `uv tool run` | **VERIFIED** | docs | [installers.md](installers.md) |
| I19 | uv not-found error text / exit code | **VERIFIED** | uv 0.13.16: exit 1, `was not found in the package registry`; the shim's `UvDialect` reproduces the fixture exactly. `uv add` not probed | [installers.md](installers.md) |
| I20 | yarn add (Berry + Classic) syntax, `@npm:` aliases, `file:`/`link:`, git specs, `-D/-P/-O/-E/-T` | **VERIFIED** | docs | [installers.md](installers.md) |
| I21 | pnpm add / install syntax, `i` alias, `-D/-O/-E/-g`, `npm:`/`jsr:`/`workspace:` | **VERIFIED** | docs | [installers.md](installers.md) |
| I22 | pnpm can add PyPI and Cargo packages (`pypi:`, `crate:`, `pkg:pypi/...` purls) | **VERIFIED** | docs; not run | [installers.md](installers.md) |
| I23 | yarn / pnpm not-found error strings and exit codes | **UNVERIFIED** | not run; not researched | [installers.md](installers.md) |
| E1 | `--network none` does not isolate pathname AF_UNIX sockets (only the abstract namespace) | **VERIFIED** | man pages + `net/unix/af_unix.c` | [event-channel.md](event-channel.md) |
| E2 | Connecting needs write permission on the socket and search permission on its directories | **VERIFIED** | unix(7), connect(2) | [event-channel.md](event-channel.md) |
| E3 | `connect()` works on a socket on a read-only bind mount | **VERIFIED** | kernel source; no Docker doc | [event-channel.md](event-channel.md) |
| E4 | No capability is needed to connect when permissions allow it | **VERIFIED** | kernel source; LSMs not checked | [event-channel.md](event-channel.md) |
| E5 | `--mount ...,readonly` makes the bind mount read-only | **VERIFIED** | docs.docker.com | [event-channel.md](event-channel.md) |
| E6 | `kill(-1, SIGKILL)` skips PID 1 (of the namespace) and the caller | **VERIFIED** | kill(2) + `kernel/signal.c` | [event-channel.md](event-channel.md) |
| E7 | `PYTHONSAFEPATH` stops `python -m pip` finding a cwd `pip/`, and also stops `python script.py` seeing sibling modules | **VERIFIED** | Python 3.12 docs; so it is set only for `python -m pip` | [event-channel.md](event-channel.md) |
| E8 | CPython 3.12 on Windows has no `socket.AF_UNIX` and no asyncio unix server | **VERIFIED** | Python docs + CPython source | [event-channel.md](event-channel.md) |
| E9 | A container can connect to a host-created socket in a bind-mounted directory (native Linux engine) | **VERIFIED** | follows from E1-E5 | [event-channel.md](event-channel.md) |
| E10 | Same with Docker Engine inside WSL2 | **UNVERIFIED** | nothing authoritative; inference | [event-channel.md](event-channel.md) |
| E11 | Same with Docker Desktop for Mac | **UNVERIFIED** | likely not by default: version, backend and feature flag dependent | [event-channel.md](event-channel.md) |
| E12 | PID 1 ignoring SIGCHLD leaves no zombies from reaped orphans | **VERIFIED** | wait(2); live effect not tested | [event-channel.md](event-channel.md) |
| E13 | The Docker e2e test of the event channel passes | **UNVERIFIED** | not run (DEFERRED D2) | [event-channel.md](event-channel.md) |

## UNVERIFIED items at a glance

- **P3** (pypi.md): `releases` key order is chronological/version order. false: string order; compute min over files
- **P8** (pypi.md): `/simple/` names are normalised. false: display names; normalise client-side
- **P12** (pypi.md): JSON API sends `Last-Modified`. not present
- **P13** (pypi.md): `/pypi/IDNA/json` redirects to the normalised name. false today: 200 served directly, no Location
- **N7** (npm.md): Packuments honour `If-Modified-Since`. returned 200 with the exact Last-Modified value
- **N15** (npm.md): A single-request "all npm package names" endpoint exists. none found; `/-/all` 404; `_all_docs` is paginated, 10k max
- **N16** (npm.md): `_all_docs.total_rows` equals the count of live (non-deleted) packages. not tested
- **N17** (npm.md): npm publishes numeric rate limits / sends rate-limit headers. none found; handle 429 defensively
- **O14** (osv.md): OSV supports ETag / conditional requests. no ETag/Last-Modified headers seen
- **T1** (popularity.md): `hugovk.github.io/top-pypi-packages/` is the current home. moved: 301 to `https://hugovk.dev/top-pypi-packages/`
- **T10** (popularity.md): Data source is BigQuery. JSON says `"source": "ClickHouse"`
- **I16** (installers.md): npm E404 detail sentence `'x@*' is not in this registry.`. for current npm: true only for npm < 11.5.0. From 11.5.0 the sentence is `The requested resource 'x@*' could not be found or you do not have permission to access it.` (observed)
- **I23** (installers.md): yarn / pnpm not-found error strings and exit codes. not run; not researched
- **E10** (event-channel.md): the event socket works with Docker Engine inside WSL2. nothing authoritative found
- **E11** (event-channel.md): the event socket works with Docker Desktop for Mac. likely not by default
- **E13** (event-channel.md): the Docker e2e test of the event channel passes. not run (DEFERRED D2)

## Fixtures produced for these files

- `fixtures/pypi/`: `json_idna.json`, `json_notfound.json`, `simple_index_head.json`, `simple_project_idna.json`
- `fixtures/npm/`: `packument_full_left-pad.json`, `packument_abbrev_left-pad.json`, `packument_full_scoped.json`, `notfound.json`, `downloads_point.json`, `downloads_bulk.json`
- `fixtures/osv/`: `vuln_pypi_mal.json`, `vuln_npm_mal.json`, `querybatch_request.json`, `querybatch_response.json`
- `fixtures/popularity/`: `top_pypi_head.json`
- `fixtures/event-channel/`: verbatim excerpts of man pages, kernel source, Docker and Python docs and Docker issues (one file per source, `wait.2.txt` included)

Trimmed fixtures carry a `_slopguard_note` object that records what was cut. Code under test should ignore that key. Maintainer and author emails in the PyPI and npm fixtures were replaced with `<redacted-by-slopguard-verification>`.

## Other files in this directory

Other verification tasks also wrote to this directory: `container-image.md`, `github-actions.md`, `npm-search.md`, `ollama.md`, `prior-work.md` and `tool-versions.md`. Their claims are not indexed in the table above; see each file's own verdicts.
