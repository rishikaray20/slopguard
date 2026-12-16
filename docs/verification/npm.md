# npm registry / downloads / replication verification

Probed: 2026-12-17 (local date; server time 2026-12-16 ~18:50 GMT).
Client: `curl 8.15.0`, `-sS -m 20`, TLS verification on, `User-Agent: slopguard-verification/0.1`.

## Sources

Official docs:
- https://github.com/npm/registry/blob/main/docs/download-counts.md (fetched raw from `raw.githubusercontent.com/npm/registry/main/docs/download-counts.md`)
- https://github.blog/changelog/2025-02-27-changes-and-deprecation-notice-for-npm-replication-apis/ (301 to `blog.github.com/...`)
- https://github.blog/changelog/2025-04-22-reminder-for-changes-to-npm-replication-feeds-apis/
- https://github.com/orgs/community/discussions/152515 (npm's migration guide for the replication APIs, linked from the changelog)
- https://blog.npmjs.org/post/164799520460/api-rate-limiting-rolling-out and https://blog.npmjs.org/post/187698412060/acceptible-use (archived npm blog; old)

Probed endpoints:
- `GET https://registry.npmjs.org/left-pad` (full and with `Accept: application/vnd.npm.install-v1+json`)
- `GET https://registry.npmjs.org/@sindresorhus%2fis`, `/@sindresorhus/is`, `/%40sindresorhus%2Fis`
- `GET https://registry.npmjs.org/slopguard-verify-nonexistent-zq9x` (both Accept variants)
- `GET https://registry.npmjs.org/-/all`
- `GET https://api.npmjs.org/downloads/point/last-week/{left-pad | left-pad,react,lodash | left-pad,@sindresorhus/is | @sindresorhus/is | slopguard-verify-nonexistent-zq9x | left-pad,slopguard-verify-nonexistent-zq9x}`
- `GET https://replicate.npmjs.com/`, `/_changes?limit=2`, `/registry/_changes?...`, `/_all_docs?limit=2`, `/registry/_all_docs?...`

## Fixtures (`fixtures/npm/`)

| File | Content | Trimmed? |
|---|---|---|
| `packument_full_left-pad.json` | full packument | Yes: kept `_id, name, dist-tags, versions (0.0.0, 1.0.1, 1.3.0 of 15), time (all 17 entries), maintainers, description, repository, license`; dropped `_rev, bugs, author, homepage, keywords, readme, readmeFilename, users`. Emails replaced with a placeholder. `_slopguard_note` added. |
| `packument_abbrev_left-pad.json` | abbreviated (corgi) packument | Yes: versions trimmed to 3 of 15; all top-level keys (`name, dist-tags, versions, modified`) kept. |
| `packument_full_scoped.json` | `@sindresorhus/is` full packument | Yes: versions trimmed to 3 of 63; `time` trimmed to `created`, `modified` + those 3 versions (of 65 entries); same dropped keys as above; emails redacted. |
| `notfound.json` | `{"status": 404, "body": "{\"error\":\"Not found\"}"}` | No |
| `downloads_point.json` | point/last-week/left-pad | No (raw) |
| `downloads_bulk.json` | point/last-week/left-pad,react,lodash | No (raw) |

## Observations

### 1. Full packument `GET https://registry.npmjs.org/<name>`

- `200`, `Content-Type: application/json`, 22,573 bytes, served by Cloudflare (`Server: cloudflare`, `CF-Cache-Status: HIT`, `Age`).
- `Cache-Control: public, max-age=300`, `ETag: "0d84c3c4bfeeed96237c043e23fbfaea"`, `Last-Modified: Wed, 18 Nov 2026 13:37:04 GMT`, `Vary: accept-encoding, accept`. <!-- pragma: allowlist secret -->
- Top-level keys: `_id, _rev, name, dist-tags, versions, time, bugs, author, license, homepage, keywords, repository, description, maintainers, readme, readmeFilename, users`.
- `time` is an object: `time.created` (`"2014-03-14T09:09:20.762Z"`), `time.modified` (`"2026-11-18T13:37:02.787Z"`), plus one key per version (`time["1.3.0"]`). ISO 8601 with `Z`.
- `maintainers`: array of `{"name", "email"}`.
- `dist-tags`: `{"latest": "1.3.0"}`.
- `versions["<v>"]` keys include `name, version, dist, maintainers, _npmUser, deprecated, scripts, ...`. `versions["1.3.0"].deprecated = "use String.prototype.padStart()"` (deprecation is a per-version string field).
- With `Accept-Encoding: gzip`: `Content-Encoding: gzip` and a **weak** ETag `W/"0d84c3c4bfeeed96237c043e23fbfaea"` (same hash). <!-- pragma: allowlist secret -->

### 2. Abbreviated packument (`Accept: application/vnd.npm.install-v1+json`)

- `200`, `Content-Type: application/vnd.npm.install-v1+json`, 8,488 bytes, `ETag: "fe103285a83c723a70a356e83b097c1e"` (differs from full doc), same `Last-Modified`/`Cache-Control`. <!-- pragma: allowlist secret -->
- **Top-level keys are exactly `name`, `dist-tags`, `versions`, `modified`.** There is NO `time` object and NO `created` field. Only the top-level `modified` string (`"2026-11-18T13:37:02.787Z"`) is present. There is also no `maintainers` key.
- Per-version keys (left-pad 1.3.0): `name, version, devDependencies, dist, deprecated`.
- Consequence: package age (`time.created`) needs the FULL packument.

### 3. Scoped package URL encoding

All three forms returned `200` with identical body/ETag (`"92ae2e2053e54557b77f1ba5ddd28dc1"`, 202,184 bytes): <!-- pragma: allowlist secret -->
- `https://registry.npmjs.org/@sindresorhus%2fis`
- `https://registry.npmjs.org/@sindresorhus/is`
- `https://registry.npmjs.org/%40sindresorhus%2Fis`

The registry accepts both `@scope%2fname` and `@scope/name` today. `@scope%2fname` is the conservative choice. The npm-package-arg `escapedName` convention uses `%2f`, but this was not re-checked here.

### 4. Not found

`GET https://registry.npmjs.org/slopguard-verify-nonexistent-zq9x` -> `404`, `Content-Type: application/json`, body `{"error":"Not found"}` (21 bytes), `Cache-Control: public, max-age=300`. Identical with the abbreviated Accept header. Legacy `GET https://registry.npmjs.org/-/all` -> `404` `{"code":"ResourceNotFound","message":"/-/all does not exist"}`.

### 5. Conditional requests

- Full doc, `If-None-Match: "0d84c3c4..."` -> **`304 Not Modified`**.
- Abbreviated doc, `If-None-Match: "fe103285..."` (+ abbreviated Accept) -> **`304`**.
- gzip, `If-None-Match: W/"0d84c3c4..."` + `Accept-Encoding: gzip` -> **`304`**.
- `If-Modified-Since: <the exact Last-Modified value>` -> **`200`** (full body). `Last-Modified` is sent, but IMS revalidation did not produce a 304 in this test. Use ETag.

### 6. Downloads API

- Point: `GET https://api.npmjs.org/downloads/point/last-week/left-pad` -> `200`, `application/json; charset=utf-8`, `Cache-Control: public, max-age=300`, `Last-Modified`, no ETag.
  Body: `{"downloads":1884745,"start":"2026-12-09","end":"2026-12-15","package":"left-pad"}`.
- Bulk: `GET https://api.npmjs.org/downloads/point/last-week/left-pad,react,lodash` -> `200`. Body is an object keyed by package name: `{"left-pad":{"downloads":...,"package":"left-pad","start":...,"end":...},"react":{...},"lodash":{...}}`.
- Bulk with an unknown name: `left-pad,slopguard-verify-nonexistent-zq9x` -> `200`, the unknown key maps to **`null`**: `{"left-pad":{...},"slopguard-verify-nonexistent-zq9x":null}`.
- Single unknown: `404` `{"error":"package slopguard-verify-nonexistent-zq9x not found"}`.
- Scoped in bulk: `left-pad,@sindresorhus/is` -> **`400`** `{"error":"scoped packages are not currently supported in bulk lookups"}`.
- Scoped single: `/downloads/point/last-week/@sindresorhus/is` -> `200` (unencoded slash works).
- Docs: "Bulk queries are limited to at most *128* packages at a time and at most *365 days* of data." "Scoped packages are not yet supported in bulk queries." Other queries: at most 18 months of data; earliest date 2015-01-10. The 128 limit was taken from the docs and not probed.
- Edge: a bulk request with exactly ONE name is the same URL as a point request, so it returns the single-package shape (`{downloads,start,end,package}`), not the keyed object. Code that batches must branch on batch size.

### 7. Replication feed (`replicate.npmjs.com`) status

- Changelog 2025-02-27: new replication endpoints available from 2025-03-18; old ones "fully deprecated" on **2025-05-29**. The opt-in header `npm-replication-opt-in: true` has been ignored since then, and all traffic goes to the new APIs.
- Migration guide (community discussion 152515): supported endpoints `GET https://replicate.npmjs.com/registry/_changes`, `GET/POST .../registry/_all_docs`, `HEAD/GET https://replicate.npmjs.com/`. `include_docs` is not supported anywhere, and replicate no longer serves packuments. `_changes` streaming modes (`feed=continuous/longpoll/eventsource`) were removed, so paginate with `since`. `_all_docs` `skip` was removed, so paginate with `startkey`. `limit` defaults to 1000, **max 10000**.
- Probed (without any opt-in header):
  - `GET https://replicate.npmjs.com/` -> `200` `{"db_name":"registry","engine":"npm-replicate","doc_count":4737219,"update_seq":153182065}`, `Cache-Control: public, max-age=14400`.
  - `/_changes?limit=2` and `/registry/_changes?limit=2` -> `200` `{"results":[{"seq":..,"id":"<name>","changes":[{"rev":".."}],"deleted":true?}],"last_seq":..}`. Both paths work.
  - `_changes?limit=1&include_docs=true` -> `400 "Bad Request"`. `limit=10001` -> `400`. `limit=10000` -> `200`.
  - `/_all_docs?limit=2` -> `200` `{"total_rows":4737218,"offset":0,"rows":[{"id","key","value":{"rev"}}]}`. `limit=10001` -> `400`.
- **There is no single-request "all package names" endpoint for npm.** `/-/all` returns 404. `_all_docs` paginated at 10,000 rows takes about 474 requests for about 4.74 M rows, and `total_rows` may include deleted or unpublished documents (not verified).
- No ETag on replicate responses; `last-modified` is present.

### 8. Rate limits

- No rate-limit headers (`X-RateLimit-*`, `RateLimit-*`, `Retry-After`) were seen on registry, downloads or replicate responses.
- The only official statements found are archived npm blog posts: tools should handle HTTP `429`, and (2019 "acceptable use") up to 5 million registry requests per month are acceptable. No current docs.npmjs.com page with numeric limits was found.

## Verdicts

| # | Claim | Verdict |
|---|---|---|
| N1 | Full packument has `name`, `time.created`, `time.modified`, `time[<version>]`, `maintainers`, `versions`, `dist-tags` | VERIFIED |
| N2 | Abbreviated packument (`application/vnd.npm.install-v1+json`) has only top-level `modified`; no `time`, no `created`, no `maintainers` | VERIFIED |
| N3 | Scoped names work as `@scope%2fname` | VERIFIED |
| N4 | Scoped names also work unencoded `@scope/name` | VERIFIED (both accepted today) |
| N5 | Nonexistent package -> `404` `{"error":"Not found"}` | VERIFIED |
| N6 | Packuments return ETag and honour `If-None-Match` (304), including the weak gzip ETag | VERIFIED |
| N7 | Packuments honour `If-Modified-Since` | UNVERIFIED (returned 200 with the exact Last-Modified value) |
| N8 | Point downloads shape `{downloads,start,end,package}` | VERIFIED |
| N9 | Bulk downloads: comma-separated, response keyed by name; unknown names -> `null` | VERIFIED |
| N10 | Bulk max 128 packages, max 365 days | VERIFIED (docs only; not probed) |
| N11 | Scoped packages rejected in bulk (`400`, "scoped packages are not currently supported in bulk lookups") | VERIFIED |
| N12 | A one-name "bulk" request returns the single (unkeyed) shape | VERIFIED (same URL as point request) |
| N13 | Replication `_changes` deprecated/changed in 2025 (cut-over 2025-05-29), now `since`-paginated, `limit` max 10000, no `include_docs` | VERIFIED (changelog + guide + probe) |
| N14 | `replicate.npmjs.com/_changes` still answers today | VERIFIED |
| N15 | A single-request "all npm package names" endpoint exists | UNVERIFIED (none found; `/-/all` 404; `_all_docs` is paginated, 10k max) |
| N16 | `_all_docs.total_rows` equals the count of live (non-deleted) packages | UNVERIFIED |
| N17 | npm publishes numeric rate limits / sends rate-limit headers | UNVERIFIED (none found; handle 429 defensively) |
| N18 | Registry cache TTL `max-age=300`; replicate `max-age=14400` | VERIFIED (observed) |
