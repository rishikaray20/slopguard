# OSV / OpenSSF malicious-packages verification

Probed: 2026-12-17. Client: `curl 8.15.0`, `-sS -m 20`, TLS verification on, `User-Agent: slopguard-verification/0.1`.

## Sources

Official docs:
- https://ossf.github.io/osv-schema/ (OSV schema, "Version 1.9.3 (November 30, 2026)" at time of fetch)
- https://google.github.io/osv.dev/api/ (API index + FAQ)
- https://google.github.io/osv.dev/post-v1-query/
- https://google.github.io/osv.dev/post-v1-querybatch/
- https://osv.dev/docs/osv_service_v1.swagger.json (OpenAPI spec)
- https://github.com/ossf/malicious-packages (README.md, CONTRIBUTING.md fetched via raw.githubusercontent.com)

Probed endpoints:
- `GET https://api.github.com/repos/ossf/malicious-packages/contents/osv/malicious/pypi` and `.../npm` (only to pick real package names; the listing is truncated by GitHub to 1000 entries)
- `POST https://api.osv.dev/v1/query` (`0requests`/PyPI, `000webhost-api`/npm, `colourama`/PyPI, `crossenv`/npm)
- `GET https://api.osv.dev/v1/vulns/MAL-2026-15859`, `GET https://api.osv.dev/v1/vulns/MAL-2024-11850`, `GET https://api.osv.dev/v1/vulns/MAL-0000-0000000`
- `POST https://api.osv.dev/v1/querybatch` (3 probes)

## Fixtures (`fixtures/osv/`)

| File | Content | Trimmed? |
|---|---|---|
| `vuln_pypi_mal.json` | `GET /v1/vulns/MAL-2026-15859` (PyPI `0requests`) | No (pretty-printed) |
| `vuln_npm_mal.json` | `GET /v1/vulns/MAL-2024-11850` (npm `000webhost-api`) | No (pretty-printed) |
| `querybatch_request.json` | the exact request body sent | n/a |
| `querybatch_response.json` | the response | No (pretty-printed) |

## Observations

### 1. MAL- identifier prefix

- The OSV schema's ID prefix registry lists **`MAL` = "Malicious Packages Repository"**, with "How to contribute: https://github.com/ossf/malicious-packages/blob/main/CONTRIBUTING.md".
- The malicious-packages CONTRIBUTING says new reports are created as `MAL-0000-[name].json` and "`id` - assigned automatically, do not set". Reports live at `osv/malicious/<ecosystem>/<package-name>/MAL-YYYY-N.json` (e.g. `osv/malicious/pypi/0requests/`).
- IDs observed on api.osv.dev: `MAL-2026-15859`, `MAL-2024-11850` (format `MAL-<year>-<number>`).

### 2. Real MAL advisories

**PyPI: `MAL-2026-15859`** ("Malicious code in 0requests (PyPI)").
- Keys: `id, summary, details, modified, published, database_specific, references, affected, schema_version, credits`. No `aliases`. `schema_version: "1.9.0"`.
- `affected[0].package = {"name":"0requests","ecosystem":"PyPI","purl":"pkg:pypi/0requests"}`, `affected[0].versions = ["0.0.1"]`, no `ranges`.
- `details` contains "Category: PROBABLY_PENTEST". MAL entries are not all equally severe.
- `database_specific["malicious-packages-origins"]` is a list of `{source, sha256, versions, id, import_time, modified_time}`.
- `modified: "2026-09-04T01:00:05.967093326Z"` (nanosecond precision on the vulns endpoint).

**npm: `MAL-2024-11850`** ("Malicious code in 000webhost-api (npm)").
- Has `aliases: ["GHSA-vf5j-4wqr-2qgx"]`, `schema_version: "1.7.3"`.
- `affected[0].package = {"name":"000webhost-api","ecosystem":"npm","purl":"pkg:npm/000webhost-api"}`, `affected[0].ranges = [{"type":"SEMVER","events":[{"introduced":"0"}]}]` (all versions), `versions: ["999.9.9"]`.

Unknown ID: `GET /v1/vulns/MAL-0000-0000000` -> `404` `{"code":5,"message":"Vulnerability not found"}`.

Response headers on api.osv.dev: `content-type: application/json`, `server: Google Frontend`, `Content-Length`. **No `ETag`, `Last-Modified`, `Cache-Control` or rate-limit headers** were seen. Conditional requests are not supported in practice.

### 3. Package-only queries (no version)

- `POST /v1/query` with `{"package":{"name":"0requests","ecosystem":"PyPI"}}` -> `200` `{"vulns":[<full OSV objects>]}`. A package with no records -> `200` `{}` (e.g. `colourama`/PyPI returned `{}`).
- `POST /v1/querybatch` with the body in `querybatch_request.json` (three package-only queries: `0requests`/PyPI, `000webhost-api`/npm, `idna`/PyPI) -> `200`, 448 bytes:
  ```
  {"results":[
    {"vulns":[{"id":"MAL-2026-15859","modified":"2026-09-04T01:00:05.967093Z"}]},
    {"vulns":[{"id":"MAL-2024-11850","modified":"2025-01-14T00:57:13.095718Z"}]},
    {"vulns":[{"id":"GHSA-65pc-fj4g-8rjx",...},{"id":"GHSA-jjg7-2v4v-x38h",...},{"id":"PYSEC-2024-60",...},{"id":"PYSEC-2026-215",...}]}]}
  ```
  - Package-only queries **are accepted** and match every version.
  - Each result has only `id` and `modified` (microsecond precision here, vs nanoseconds on `/v1/vulns`). Docs: "Returns vulnerability ids and modified field only. The response ordering will be guaranteed to match the input."
  - **The "clean" package `idna` returns 4 ordinary vulnerabilities (GHSA/PYSEC).** A non-empty result does NOT mean malicious. Slopguard must filter on `id.startswith("MAL-")`. A MAL record can also carry a GHSA alias, but batch results only list the primary id.
  - A package with no records returns an **empty object `{}`** in its slot (no `vulns` key). Verified with `slopguard-verify-nonexistent-zq9x`/PyPI.
- PyPI name matching: querying `IDNA`/PyPI returned the same 4 ids as `idna`. Docs: "PyPI names are normalized as described in PEP 503"; npm names are matched exactly.
- **Ecosystem strings are case-sensitive**: `"ecosystem":"pypi"` made the WHOLE batch fail with `400` `{"code":3,"message":"error in query at index 1: rpc error: code = InvalidArgument desc = invalid ecosystem"}`. Use exactly `PyPI` and `npm`.

### 4. Limits and pagination

- Swagger summary for `/v1/querybatch`: "This currently allows a maximum of **1000** package versions to be included in a single query." The limit was not probed, and the error returned above 1000 queries is unverified.
- Pagination (`post-v1-querybatch`): results carry `next_page_token` when "An individual query within the queryset returns more than 1,000 vulnerabilities" or "The entire queryset returns more than 3,000 vulnerabilities total". Re-query only those queries with `page_token`. For `/v1/query`: paginated above 1,000 vulns or after 20 s.
- FAQ (`/api/`): "Is the API rate limited? Currently there are no limits on the API." Response size limit: "32MiB when using HTTP/1.1. There is no limit when using HTTP/2."
- Each item must use either `version` or a versioned purl, not both (400 otherwise).

## Verdicts

| # | Claim | Verdict |
|---|---|---|
| O1 | OpenSSF malicious-packages uses the `MAL-` prefix (in the OSV schema prefix list) | VERIFIED |
| O2 | `GET https://api.osv.dev/v1/vulns/<id>` returns the full OSV record; unknown -> 404 `{"code":5,...}` | VERIFIED |
| O3 | Real PyPI MAL record exists (`MAL-2026-15859`, `0requests`) | VERIFIED |
| O4 | Real npm MAL record exists (`MAL-2024-11850`, `000webhost-api`) | VERIFIED |
| O5 | `querybatch` accepts package-only (name+ecosystem, no version) queries | VERIFIED |
| O6 | `querybatch` returns only `id` + `modified` per vuln, in input order | VERIFIED |
| O7 | No-match slot is `{}` (no `vulns` key) | VERIFIED |
| O8 | Pagination via `next_page_token` / `page_token` (thresholds 1,000 per query / 3,000 per batch) | VERIFIED (docs; not triggered) |
| O9 | Max 1000 queries per batch | VERIFIED (swagger text; not probed) |
| O10 | Error returned when >1000 queries are sent | UNVERIFIED |
| O11 | Ecosystem names are case-sensitive (`PyPI`, `npm`); one bad item fails the whole batch with 400 | VERIFIED |
| O12 | OSV normalises PyPI names (PEP 503) | VERIFIED (docs + `IDNA` probe) |
| O13 | OSV API has no rate limit | VERIFIED (FAQ wording "Currently there are no limits") |
| O14 | OSV supports ETag / conditional requests | UNVERIFIED (no ETag/Last-Modified headers seen) |
| O15 | Non-MAL ids appear for ordinary packages in package-only queries (must filter by prefix) | VERIFIED |
| O16 | Withdrawn MAL records are excluded from query results | UNVERIFIED (not tested) |
