# PyPI API verification

Probed: 2026-12-17 (local date; server `Date:` headers read `Wed, 16 Dec 2026 18:49 GMT`).
Client: `curl 8.15.0`, `-sS -m 20`, TLS verification on, `User-Agent: slopguard-verification/0.1`.

## Sources

Official docs:
- https://docs.pypi.org/api/ (API policies: caching, rate limiting, preferences)
- https://docs.pypi.org/api/json/ (JSON API)
- https://docs.pypi.org/api/index-api/ (Index / Simple API, PEP 503 + PEP 691)
- https://packaging.python.org/en/latest/specifications/simple-repository-api/ (living spec, includes PEP 700 fields)
- https://packaging.python.org/en/latest/specifications/name-normalization/ (PEP 503 normalisation)

Probed endpoints:
- `GET https://pypi.org/pypi/idna/json`
- `GET https://pypi.org/pypi/slopguard-verify-nonexistent-zq9x/json`
- `GET https://pypi.org/pypi/IDNA/json`, `GET https://pypi.org/pypi/Typing.Extensions/json`, `GET https://pypi.org/pypi/IDNA/3.10/json`
- `GET https://pypi.org/simple/` with `Accept: application/vnd.pypi.simple.v1+json`, `Accept-Encoding: gzip`
- `GET https://pypi.org/simple/idna/`, `GET https://pypi.org/simple/IDNA/`, `GET https://pypi.org/simple/slopguard-verify-nonexistent-zq9x/` (same Accept header)
- Conditional `If-None-Match` requests against `/pypi/idna/json` and `/simple/`

## Fixtures (`fixtures/pypi/`)

| File | Content | Trimmed? |
|---|---|---|
| `json_idna.json` | `/pypi/idna/json` | Yes: `info` reduced to name/version/author/author_email/maintainer/maintainer_email/summary/home_page/project_urls/license/requires_python/yanked/yanked_reason/package_url/project_url/release_url (emails replaced with a placeholder); `releases` reduced to 5 versions (`0.1` (empty list), `0.2`, `3.10`, `3.21`, `3.22`); `urls`, `last_serial`, `ownership`, `vulnerabilities` kept whole. A `_slopguard_note` key was added. |
| `json_notfound.json` | `{"status": 404, "body": "{\"message\": \"Not Found\"}"}` | No (wrapper only) |
| `simple_index_head.json` | `/simple/` JSON: `meta` + first 50 of 969,181 `projects` | Yes; `_slopguard_note` added with sizes/ETag |
| `simple_project_idna.json` | `/simple/idna/` JSON: `files` trimmed from 79 to 5; `versions`, `meta`, `name`, `project-status` intact | Yes; `_slopguard_note` added |

## Observations

### 1. JSON API: `GET https://pypi.org/pypi/<name>/json`

- Status `200`, `content-type: application/json`, 68,712 bytes identity (17,516 bytes with `Accept-Encoding: gzip` -> `content-encoding: gzip`).
- Headers: `etag: "kgWvin2NLJxeJ6cAB+o6pw"`, `cache-control: max-age=900, public`, `x-pypi-last-serial: 44917849`, `X-Cache: MISS, HIT, HIT`, `X-Cache-Hits`, `Vary: Accept-Encoding`. No `Last-Modified`, no rate-limit headers (`X-RateLimit-*`, `RateLimit-*`, `Retry-After`) were present.
- Top-level keys: `info`, `last_serial`, `ownership`, `releases`, `urls`, `vulnerabilities`.
- `info` keys (30): `author, author_email, bugtrack_url, classifiers, description, description_content_type, docs_url, download_url, downloads, dynamic, home_page, keywords, license, license_expression, license_files, maintainer, maintainer_email, name, package_url, platform, project_url, project_urls, provides_extra, release_url, requires_dist, requires_python, summary, version, yanked, yanked_reason`.
  - For idna: `info.author` = `null`, `info.maintainer` = `null` (author only in `author_email`). Code must not assume author/maintainer are non-null strings.
  - `info.name` is the display name (`idna`), `info.version` the latest version (`3.22`).
- `releases`: object keyed by version string -> array of file objects. File object keys: `comment_text, core-metadata, digests, downloads, filename, has_sig, md5_digest, packagetype, python_version, requires_python, size, upload_time, upload_time_iso_8601, url, yanked, yanked_reason`.
  - `releases` keys are NOT in version order (raw order: `... '3.2','3.20','3.21','3.22','3.3', ... '3.9'`, i.e. string sort). Compute the earliest upload by taking `min(upload_time_iso_8601)` over all files, not by key order.
  - Releases can have an empty file list (`releases["0.1"] == []`).
  - Earliest upload for idna: `releases["0.2"][0].upload_time_iso_8601 = "2013-07-16T19:29:45.445020Z"`.
  - Docs mark `releases` as **deprecated** ("projects should shift to using the Index API ... In the future, each of these keys may be removed"). Also deprecated: `downloads` (always -1), `has_sig` (always false), `bugtrack_url` (always null).
- `urls`: array of file objects for the latest version (same shape as release files).
- `ownership`: `{"organization": null, "roles": [{"role": "Owner", "user": "kjd"}]}`.
- `vulnerabilities`: `[]` for idna (latest release only).

### 2. Not found

`GET https://pypi.org/pypi/slopguard-verify-nonexistent-zq9x/json` -> `404 Not Found`, `content-type: application/json`, body `{"message": "Not Found"}` (24 bytes). No `cache-control`/`etag` header on the 404.
Simple API 404 (`/simple/slopguard-verify-nonexistent-zq9x/` with the JSON Accept header) -> `404`, `content-type: text/plain; charset=UTF-8`, body `404 Not Found` (not JSON).

### 3. Conditional requests (ETag / If-None-Match)

- `If-None-Match: "kgWvin2NLJxeJ6cAB+o6pw"` on `/pypi/idna/json` -> **`304 Not Modified`** (with `ETag`, `Cache-Control: max-age=900, public`).
- The ETag depends on the content encoding: the gzip response had `etag: "mgFaJQlAZjPmMkANxnSG1w"` vs identity `"kgWvin2NLJxeJ6cAB+o6pw"`. Sending the gzip ETag together with `Accept-Encoding: gzip` -> `304`. Sending the identity ETag together with `Accept-Encoding: gzip` -> `200` (full gzip body). Store the ETag per (URL, Accept-Encoding) pair and always send the same `Accept-Encoding`.
- `/simple/` with `If-None-Match: "j0Du9CTZZJUbm1trL2X0RQ"` (+ JSON Accept + gzip) -> **`304`**.
- No `Last-Modified` header is sent, so `If-Modified-Since` cannot be used. CORS `access-control-allow-headers` lists `If-Match, If-Modified-Since, If-None-Match, If-Unmodified-Since`.
- Docs (api/ "Caching"): "Requests to the JSON, RSS and Index APIs also provide an ETag header. If you're making a lot of repeated requests, ensure your API consumer will respect this header".

### 4. Simple index: `GET https://pypi.org/simple/` with `Accept: application/vnd.pypi.simple.v1+json`

- Status `200`, `Content-Type: application/vnd.pypi.simple.v1+json`, `content-encoding: gzip` (when the request sends `Accept-Encoding: gzip`), `Content-Length: 10553279` (10.55 MB on the wire), **47,592,950 bytes (47.6 MB) decompressed**.
- `etag: "j0Du9CTZZJUbm1trL2X0RQ"`, `cache-control: max-age=600, public`, `x-pypi-last-serial: 45224454`, `Vary: Accept, Accept-Encoding`. Transfer took 0.4 s (CDN hit).
- **One request returns all project names**: 969,181 entries, no pagination fields.
- Shape: `{"meta": {"_last-serial": 45224454, "api-version": "1.4"}, "projects": [{"_last-serial": 3075854, "name": "0"}, ...]}`. Each project object has exactly the keys `name` and `_last-serial`.
- `projects[].name` is the **display name, not normalised** (112,067 of 969,181 names differ from their PEP 503 form, e.g. `00SMALINUX`, `00print_lol`). Normalise before building a lookup set.
- Only the gzip variant was downloaded (to avoid pulling 47.6 MB uncompressed); whether PyPI serves an uncompressed copy when no `Accept-Encoding` is sent was not tested.

### 5. Simple project page: `GET https://pypi.org/simple/idna/` (same Accept)

- Status `200`, `Content-Type: application/vnd.pypi.simple.v1+json`, 41,102 bytes, `etag`, `cache-control: max-age=600, public`, `x-pypi-last-serial`.
- Top-level keys: `files`, `meta` (`{"_last-serial": 44917849, "api-version": "1.4"}`), `name`, `project-status` (`{"status": "active"}`), `versions`.
- `versions`: list of 44 version strings (`"0.2"` ... `"3.22"`). It does NOT include `0.1`, which `/pypi/idna/json` lists with an empty file list (the spec says `versions` MAY include versions with no files; PyPI did not here).
- `files[]` keys: `core-metadata, data-dist-info-metadata, filename, hashes, provenance, requires-python, size, upload-time, url, yanked`. **All 79 files carry `upload-time`** (PEP 700, e.g. `"2013-07-16T19:29:45.445020Z"`).

### 6. Name normalisation and redirects

- PEP 503 normalisation (name-normalization spec): `re.sub(r"[-_.]+", "-", name).lower()`. Valid names match `^([A-Z0-9]|[A-Z0-9][A-Z0-9._-]*[A-Z0-9])\Z` (case-insensitive).
- **`/pypi/IDNA/json` did NOT redirect.** It returned `200` directly, with the same ETag/body as `/pypi/idna/json` (`info.name == "idna"`). `/pypi/Typing.Extensions/json` -> `200` directly; `/pypi/IDNA/3.10/json` -> `200`. No `Location` header.
- `/simple/IDNA/` -> **`301 Moved Permanently`**, `location: https://pypi.org/simple/idna/` (host `pypi.org`), `content-type: text/plain`.
- The spec says: "Repositories MAY redirect unnormalized URLs to the canonical normalized URL ... however clients MUST NOT rely on this redirection and MUST request the normalized URL". Slopguard should normalise before every request.

### 7. Rate limits and bulk etiquette (docs.pypi.org/api/)

- "Due to the heavy caching and CDN use, there is currently no rate limiting of PyPI APIs at the edge. The XML-RPC API may be rate limited if usage is causing degradation of service."
- "PyPI reserves the right to temporarily or permanently prohibit a consumer based on irresponsible activity."
- Guidance: set a unique `User-Agent` (contact info suggested); "Try not to make a lot of requests (thousands) in a short amount of time (minutes) ... it's preferred to make requests in serial over a longer amount of time"; organisations downloading many packages should "consider using your own index mirror or cache".
- "For periodically checking for new packages or updates to existing packages, use our RSS feeds." XML-RPC: "No new integrations should use the XML-RPC APIs as they are planned for deprecation."
- The Index API docs say "It is recommended that new integrations use the JSON version."
- No rate-limit headers were seen on any response.

## Verdicts

| # | Claim | Verdict |
|---|---|---|
| P1 | `GET https://pypi.org/pypi/<name>/json` returns 200 with `info`, `releases`, `urls`; `info.name/version/author/maintainer/summary` exist | VERIFIED (author/maintainer may be `null`) |
| P2 | Release file objects carry `upload_time_iso_8601` | VERIFIED |
| P3 | `releases` key order is chronological/version order | UNVERIFIED (false: string order; compute min over files) |
| P4 | `releases` is deprecated in the JSON API | VERIFIED (docs) |
| P5 | Nonexistent project -> `404`, JSON body `{"message": "Not Found"}` | VERIFIED |
| P6 | `/simple/` with `Accept: application/vnd.pypi.simple.v1+json` returns ALL project names in ONE request | VERIFIED (969,181 names) |
| P7 | `/simple/` size: ~10.6 MB gzip on the wire, ~47.6 MB decompressed; `content-encoding: gzip` | VERIFIED |
| P8 | `/simple/` names are normalised | UNVERIFIED (false: display names; normalise client-side) |
| P9 | `/simple/` returns an ETag and honours `If-None-Match` (304) | VERIFIED |
| P10 | `/simple/<project>/` JSON has `upload-time` per file (PEP 700) and a `versions` list | VERIFIED |
| P11 | JSON API sends ETag and honours `If-None-Match` with 304 | VERIFIED (ETag is per content encoding) |
| P12 | JSON API sends `Last-Modified` | UNVERIFIED (not present) |
| P13 | `/pypi/IDNA/json` redirects to the normalised name | UNVERIFIED (false today: 200 served directly, no Location) |
| P14 | `/simple/IDNA/` redirects (301) to `https://pypi.org/simple/idna/` | VERIFIED |
| P15 | Clients must not rely on redirects and must request normalised names | VERIFIED (spec) |
| P16 | PEP 503 normalisation `re.sub(r"[-_.]+", "-", name).lower()` | VERIFIED (spec) |
| P17 | No edge rate limiting on PyPI JSON/Index APIs; no rate-limit headers | VERIFIED (docs + observed) |
| P18 | Bulk guidance: unique User-Agent, avoid thousands of requests in minutes, use a mirror/cache, RSS for change polling | VERIFIED (docs) |
| P19 | Cache TTLs: JSON `max-age=900`, Simple `max-age=600` | VERIFIED (observed) |
