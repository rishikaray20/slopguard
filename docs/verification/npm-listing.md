# npm name listing endpoints (replicate.npmjs.com, registry root)

Date: 2026-12-17 (local). Server time for the probes was 2026-12-17 03:33-03:37 GMT, taken from the `Date` headers in the fixtures.
Client: `curl` from Git Bash, `-sS --max-time 20`, TLS verification on, `User-Agent: slopguard-verification/0.1`. No opt-in header, no credentials.
Request budget: 12 GETs/HEAD/POST to `replicate.npmjs.com` and `registry.npmjs.org`, 3 to `docs.npmjs.com`/`blog.npmjs.org`, and 8 to GitHub (three changelog posts, the discussion page fetched twice, the raw README and the raw Terms `.mdx`, one unauthenticated `api.github.com` repo lookup). Read-only throughout.
Verifier pass (same day, 03:40-03:41 GMT): 7 more replicate requests (`GET /`, `GET /registry/`, `/_all_docs?limit=3` and `/registry/_all_docs?limit=3`, `/_changes?limit=3` and `/registry/_changes?limit=3`, `/registry/_all_docs?limit=10001`) and one re-fetch of each cited document to check the quoted wording. The re-probes are appended, clearly marked, to `replicate_root.txt`, `replicate_all_docs_limit3.txt` and `replicate_changes_limit3.txt`.

Related files, not edited here: [npm.md](npm.md) (N13-N18 cover the same feed from an earlier probe the same day) and [ADR 0004](../adr/0004-metadata-sourcing-and-snapshots.md).

## Sources

Official npm / GitHub documents (fetched in this session; excerpts are in the fixtures):
- https://github.com/orgs/community/discussions/152515: "npm replication API changes and migration guide", posted by npm staff (monishcm) on 2025-02-26 and linked from the changelog. This is the only current specification of the replication API that was found.
- https://github.blog/changelog/2025-02-27-changes-and-deprecation-notice-for-npm-replication-apis/ (301 to `blog.github.com/changelog/...`, 200)
- https://github.blog/changelog/2025-04-22-reminder-for-changes-to-npm-replication-feeds-apis/ (301, then 200)
- https://github.blog/changelog/2021-09-08-npm-couchdb-upgrade-will-reset-sequence-number/ (301, then 200)
- https://docs.npmjs.com/policies/open-source-terms (200, "last updated ... March 10, 2022"), plus its source `raw.githubusercontent.com/npm/documentation/main/content/policies/open-source-terms.mdx`
- https://docs.npmjs.com/policies/crawlers ("Replication and web crawler policy", 200)
- https://github.com/npm/registry-follower-tutorial (raw README, 200; `api.github.com/repos/npm/registry-follower-tutorial`, 200)
- https://blog.npmjs.org/post/187698412060/acceptible-use (archived npm blog, 2019; 200)

Searches for newer changes (WebSearch): `replicate.npmjs.com _all_docs changelog 2026`, `github.blog changelog npm replication API` (restricted to github.blog), and `npm "replicate.npmjs.com" 2026 change OR deprecation OR rate limit`. None of them found an official replication change after 2025-04-22. The 2026 npm changelog entries they did find are about tokens and 2FA.

Probed endpoints:
- `GET` and `HEAD https://replicate.npmjs.com/`, `GET https://replicate.npmjs.com/registry/`
- `GET https://replicate.npmjs.com/_all_docs?limit=3`, `GET https://replicate.npmjs.com/_changes?limit=3`
- `GET /registry/_all_docs?startkey="left-pad"&limit=3`, `?startkey="@"&limit=3`, `?descending=true&limit=3`, `?limit=10000` (gzip; body summarised)
- `POST /registry/_all_docs` with `{"keys":["left-pad","is-number","zz-slopguard-probe-404"]}`
- `GET /registry/_changes?descending=true&limit=3`
- `GET https://registry.npmjs.org/`

## Fixtures (`fixtures/npm-listing/`)

| File | Content | Trimmed? |
|---|---|---|
| `replicate_root.txt` | `GET /` headers + body | No (`set-cookie` value redacted; the same applies to every probe fixture) |
| `replicate_root_head.txt` | `HEAD /` headers | No |
| `replicate_registry_db.txt` | `GET /registry/` headers + body | No |
| `replicate_all_docs_limit3.txt` | `GET /_all_docs?limit=3` | No |
| `replicate_changes_limit3.txt` | `GET /_changes?limit=3` | No |
| `replicate_all_docs_startkey.txt` | `startkey="left-pad"&limit=3` | No |
| `replicate_all_docs_startkey_scoped.txt` | `startkey="@"&limit=3` | No |
| `replicate_all_docs_descending.txt` | `descending=true&limit=3` | No |
| `replicate_changes_descending.txt` | `_changes?descending=true&limit=3` | No |
| `replicate_all_docs_post_keys.txt` | `POST _all_docs` with `keys` | No |
| `replicate_all_docs_limit10000_summary.json` | summary of one 10,000-row page: sizes, counts, first and last 3 rows | Yes: the 1,009,477-byte body is reduced to its counts plus 6 rows (see `_slopguard_note`) |
| `registry_root.txt` | `GET https://registry.npmjs.org/` | No |
| `doc_migration_guide_152515_excerpt.txt` | the announcement body verbatim, plus selected staff and user replies | Yes: page chrome and UI-noise lines removed |
| `doc_changelog_2025-02-27_excerpt.txt`, `doc_changelog_2025-04-22_excerpt.txt`, `doc_changelog_2021-09-08_excerpt.txt` | changelog post bodies | Yes: page chrome removed |
| `doc_open_source_terms_excerpt.txt` | the Terms' scope, "last updated" line, Public APIs and Acceptable Use sentences, and the `.mdx` source line | Yes |
| `doc_crawler_policy_excerpt.txt` | the "Replication and web crawler policy" text | Yes |
| `doc_follower_tutorial_status.txt` | repo `archived`/`pushed_at` and README lines that use `include_docs`/`changes-stream` | Yes |
| `doc_npm_blog_2019_acceptable_use_excerpt.txt` | the 2019 "five million requests" paragraph | Yes |

## Observations

### 1. `GET https://replicate.npmjs.com/` (root)

- `200`, `Content-Type: application/json`, `Content-Length: 90`, `Server: cloudflare`, `cf-cache-status: HIT`, `Cache-Control: public, max-age=14400`, an `expires` header 4 h ahead, and `last-modified` equal to the `Date` header. There is **no ETag**.
- Body at `Date: Thu, 17 Dec 2026 03:33:46 GMT`:
  `{"db_name":"registry","engine":"npm-replicate","doc_count":4738438,"update_seq":153279081}`
- `HEAD /` returned `200` with the same headers (`Content-Length: 90`), `cf-cache-status: EXPIRED`.
- `GET /registry/` returned `200` with the same **body** shape: `{"db_name":"registry","engine":"npm-replicate","doc_count":4738442,"update_seq":153279239}` (03:35:31 GMT). Its **headers differ**: `cf-cache-status: DYNAMIC` and no `Cache-Control`, `last-modified` or `expires`, so `/registry/` is not edge-cached while `/` is (the root above was a Cloudflare `HIT`).
- Verifier re-probe at 03:40:34 GMT, same second: `/registry/` (DYNAMIC) gave `doc_count 4738476, update_seq 153279903`; `/` (`HIT`) gave `doc_count 4738476, update_seq 153279899`. The cached root lagged by 4 sequence numbers. The root value in NL1 came from a cached (`HIT`) response, so it may be slightly behind the live database.
- `engine` is `"npm-replicate"`, not CouchDB. In the migration discussion, a non-staff user (Clashsoft, 2025-08-12) wrote that the endpoints are related to CouchDB only historically. npm staff did not confirm this in the fetched page.

### 2. `GET /_all_docs?limit=3` and `GET /_changes?limit=3`

- `/_all_docs?limit=3` -> `200`, 558 bytes, `Cache-Control: public, max-age=14400`, `cf-cache-status: EXPIRED`:
  `{"total_rows":4738438,"offset":0,"rows":[{"id":"-","key":"-","value":{"rev":"8-d02f..."}},{"id":"-----...whynunu",...},{"id":"-----hsad-----",...}]}`.
  Each row has only `id`, `key` and `value.rev`. There is no `deleted` flag and no document. `total_rows` (4,738,438) was **equal** to the root `doc_count` read one second earlier.
- `/_changes?limit=3` (no `since`) -> `200`, 414 bytes, same cache headers:
  `{"results":[{"seq":832853,"id":"vs-deploy","changes":[{"rev":"354-..."}]},{"seq":1783991,"id":"@dsr-user-.../dsr-package-public-...","changes":[...],"deleted":true},{"seq":2494878,"id":"fire-emblem-heroes-hack",...,"deleted":true}],"last_seq":2494878}`.
  Without `since`, the feed starts at the oldest surviving sequence. Rows carry `"deleted":true` for removed documents. Scoped ids appear unencoded (`@scope/name`).
- `/registry/_changes?descending=true&limit=3` -> `200`, newest first (`seq` 153279239, 153279237, 153279235). The top `seq` equals the `/registry/` `update_seq` read in the same minute.
- **No deprecation notice** appeared in any body. No `Deprecation`, `Sunset`, `Warning` or `Link` header was sent.
- **No rate-limit headers** (`X-RateLimit-*`, `RateLimit-*`, `Retry-After`) appeared on any replicate response whose headers were saved: the 10 `replicate_*.txt` fixtures plus the verifier's 7 re-probes. The 11th original response (`limit=10000`) kept only its `Cache-Control` in the summary JSON, so its other headers are not on file. A `grep -i` over all saved header files found none.

### 3. Pagination and lookup behaviour (`_all_docs`)

- `startkey="left-pad"&limit=3` -> `200`, `offset: 3223502`, rows `left-pad`, `left-pad-ai`, `left-pad-ai-local`. Paging with `startkey` works.
- `startkey="@"&limit=3` -> `200`, `offset: 15302`, rows `@!!!!!/elemental`, `@!!!!!/javascript`, `@!!!!!/mounted-to-dom`. Scoped packages are in `_all_docs` as unencoded `@scope/name` ids, and 15,302 ids sort before `@`.
- `descending=true&limit=3` -> `200`, the last ids (`zzzz...`).
- Rows are sorted by id. The samples fit code-point order (`-` < digits < `@` < letters), but the exact collation was not verified.
- `POST /registry/_all_docs` with `{"keys":["left-pad","is-number","zz-slopguard-probe-404"]}` -> `200`, `cf-cache-status: DYNAMIC`:
  `{"total_rows":4738442,"offset":0,"rows":[{"id":"is-number",...},{"id":"left-pad",...}]}`.
  The unknown key was **silently omitted**: there is no `{"key":...,"error":"not_found"}` row as CouchDB would return. The rows came back **sorted by id, not in input order**. The maximum number of `keys` per POST was not tested and is not documented in the guide.
- One full page, `GET /registry/_all_docs?limit=10000` with `Accept-Encoding: gzip` -> `200`, `Content-Encoding: gzip`, **321,129 bytes on the wire, 1,009,477 bytes decoded, 0.95 s**, 10,000 rows (`-` ... `4-oy-1-dars-uyga-vazifa`), 0 scoped names, `value` keys `{rev}` only. `total_rows` was then 4,738,444.
- Extrapolation (arithmetic, not measured): ceil(4,738,444 / 10,000) = **474 requests**. At the observed page size that is about 152 MB gzip on the wire and about 478 MB decoded. Page sizes differ by name length, so these figures are estimates.
- The guide gives `limit` a default of 1000 and a maximum of 10000. `limit=10000` returned 200 here. `limit=10001` -> `400` was observed in [npm.md](npm.md) §7 earlier the same day (no fixture there). The verifier re-probed it: `GET /registry/_all_docs?limit=10001` -> `400`, body `"Bad Request"` (appended to `replicate_all_docs_limit3.txt`).

### 4. Registry root `GET https://registry.npmjs.org/`

- `200`, `Content-Type: application/json`, `Content-Length: 2`, body **`{}`**, `Cache-Control: public, immutable, max-age=31557600`. The body has no `doc_count`, `db_name` or any other statistics. The registry root no longer gives a package count. (`/-/all` returns 404, observed in [npm.md](npm.md) §4.)

### 5. Count drift

| When (GMT) | Source | Value |
|---|---|---|
| 2026-12-16 ~18:50 | `npm.md` §7: root `doc_count` / `_all_docs.total_rows` | 4,737,219 / 4,737,218 |
| 2026-12-17 03:33:46 | root `doc_count` | 4,738,438 |
| 2026-12-17 03:33:47 | `/_all_docs` `total_rows` | 4,738,438 |
| 2026-12-17 03:35:27-03:35:31 | POST, `startkey`, `descending` `total_rows` and `/registry/` `doc_count` | 4,738,442 (all four) |
| 2026-12-17 ~03:36 | `limit=10000` page `total_rows` | 4,738,444 |
| 2026-12-17 ~03:37 | `startkey="@"` `total_rows` | 4,738,457 |
| 2026-12-17 03:40:34-36 (verifier) | `/registry/` and `/` `doc_count`; `/_all_docs` and `/registry/_all_docs` `total_rows` | 4,738,476 (all four) |

The count grew by about 1,200 in about 9 h. `doc_count` and `total_rows` match whenever they are read at the same moment. The 1-row gap in npm.md fits a read between two writes.

### 6. Official documentation: what is supported today

- Migration guide (discussion 152515, 2025-02-26). The supported endpoints are `GET https://replicate.npmjs.com/registry/_changes`, `GET/POST https://replicate.npmjs.com/registry/_all_docs` and `HEAD/GET https://replicate.npmjs.com/`. "All other endpoints will be deprecated and return a 404". `skimdb.npmjs.com` returns a 301 to `replicate.npmjs.com`.
  - `_changes` accepts `doc_ids`, `descending`, `last-event-id`/`Last-Event-ID`, `limit` and `since`. `feed`, `include_docs`, `filter`, `heartbeat`, `timeout`, `style` and others were removed. Streaming (`longpoll`/`continuous`/`eventsource`) was removed; "Users should implement manual pagination using sequence IDs via the since parameter".
  - `_all_docs` accepts `descending`, `startkey`/`endkey` (with `_docid` variants), `inclusive_end`, `key`, `keys` and `limit`. `skip` was removed ("Use startkey ... instead"), `sorted` was removed ("The results are always sorted") and `include_docs` was removed.
  - The root returns `db_name`, `engine`, `doc_count` and `update_seq`.
  - "The `limit` parameter will have a default value of 1000 and a maximum value of 10000 across all endpoints." The guide's heading "Enforce New Rate Limits" covers only this `limit` cap. It gives **no request-rate numbers**.
  - Packuments: "`https://replicate.npmjs.com/` will no longer be supported for fetching packuments", so use `https://registry.npmjs.org/<package-name>`.
  - Staff reply, 2025-04-10 (monishcm): "`startkey` provides more stable paging, should packages get added or removed in-between requests."
  - Staff reply, 2025-07-10 (shmam): `/registry/_changes` and `/_changes` "point to the same endpoint". In this session both the unprefixed (`/_all_docs`, `/_changes`) and the `/registry/` paths returned 200. In the verifier pass the same query on both path forms (`_all_docs?limit=3`, `_changes?limit=3`) returned byte-identical bodies with the same cache headers.
  - User report, 2025-07-01 (MartinKolarik): about 27k packages had valid changes and no delete event in the feed but returned 404 from the registry. Staff reply, 2025-07-02 (jumoel): "I've updated the data in question and will try to figure out where the inconsistencies originated from." This is evidence that the feed's set of ids and the set the registry serves have not always matched.
  - User reports, 2025-09-19: Cloudflare 403 blocks for programmatic `curl` to `_changes`. npm support said this was "resolved" on 2025-09-19/20.
- Changelog 2025-02-27 and 2025-04-22: the old endpoints were fully deprecated on 2025-05-29 (12:00 UTC). After that, "all requests to the replication feeds will automatically be served by the new APIs, regardless of header usage."
- Changelog 2021-09-08: custom tools must treat the sequence number "as an opaque blob" and must not assume it increases monotonically.
- No official notice changing replicate after 2025-04-22 was found (see Sources for the searches). The newest dated item on the fetched discussion page is from 2026-01-29 (a moderator note). No npm staff reply after September 2025 is visible there.
- `npm/registry-follower-tutorial`: `archived: true`, `pushed_at: 2020-07-17`. Its README uses `changes-stream` (streaming) and `include_docs: true`, both of which are now removed. It is **not** valid current guidance.

### 7. Terms of use for bulk access

- npm Open Source Terms (docs.npmjs.com, "last updated ... March 10, 2022"):
  - "You may search for, download, publish, and manage Packages using software other than CLI via application programming interfaces that npm publicly documents or makes available for public use (Public APIs)."
  - "You will not automate access to, use, or monitor the Website [www.npmjs.com] ... You may replicate data from the Public Registry using the Public APIs per this Agreement."
  - "You will not strain infrastructure of npm Services with an unreasonable volume of requests ... But to draw one clear line, under no circumstances are five million requests to npm Services in a single month-long period by any single individual, organization, or group of affiliated companies remotely reasonable." The `.mdx` source on GitHub (line 104) has the same wording.
- Archived npm blog, 2019, "Acceptable Use": "Up to five million requests to the registry per month are considered acceptable at this time. A request rate above that threshold is considered excessive, unacceptable use."
  - Both texts place the line at 5,000,000 requests per month. The current Terms word it as a level that is never reasonable, while the 2019 post called it acceptable. Read literally, the Terms put the limit below 5 M.
  - [npm.md](npm.md) §8 says "No current docs.npmjs.com page with numeric limits was found". The Open-Source Terms are such a page. That note belongs to npm.md's owner and was not edited here.
- "Replication and web crawler policy" (docs.npmjs.com/policies/crawlers): experimental crawlers of the **website** must stay at "1 request per second or less". The policy also says "Using CouchDB replication, you can get a full copy of all metadata" in "an hour or two". That sentence is **out of date**: replicate no longer serves documents (`include_docs` was removed), so replication now yields names and revisions only, and metadata needs one registry request per package.
- A full `_all_docs` walk is about 474 requests, roughly 0.01 % of the 5 M/month line.

## Claims

| ID | Claim | Verdict | Notes |
|---|---|---|---|
| NL1 | `GET https://replicate.npmjs.com/` returns `200` JSON `{db_name:"registry", engine:"npm-replicate", doc_count, update_seq}`; `doc_count` = 4,738,438 at 2026-12-17T03:33:46Z | **VERIFIED** | `replicate_root.txt`. That response was a Cloudflare `HIT`, so the value may lag the live database slightly (verifier re-probe: root `update_seq` 4 behind `/registry/` in the same second) |
| NL2 | Root sends `Cache-Control: public, max-age=14400`, a `last-modified` equal to `Date`, no ETag; `HEAD /` sends the same headers; `GET /registry/` returns the same body shape but is uncached (`DYNAMIC`, no `Cache-Control`/`last-modified`/`expires`) | **VERIFIED** | `replicate_root.txt`, `replicate_root_head.txt`, `replicate_registry_db.txt`. Corrected by the verifier: the original wording implied `/registry/` had the same headers |
| NL3 | `GET /_all_docs?limit=3` -> `200` `{total_rows, offset, rows:[{id,key,value:{rev}}]}`, sorted by id, no documents, no `deleted` flag | **VERIFIED** | `replicate_all_docs_limit3.txt` |
| NL4 | `GET /_changes?limit=3` -> `200` `{results:[{seq,id,changes:[{rev}],deleted?}], last_seq}`; deleted docs are flagged `deleted:true`; `descending=true` returns newest first | **VERIFIED** | `replicate_changes_limit3.txt`, `replicate_changes_descending.txt` |
| NL5 | No deprecation notice (body or `Deprecation`/`Sunset`/`Warning`/`Link` headers) on replicate responses today | **VERIFIED** | all `replicate_*.txt` (10 header sets plus the verifier's re-probes) |
| NL6 | Replicate responses carry no rate-limit headers (`X-RateLimit-*`, `RateLimit-*`, `Retry-After`) | **VERIFIED** | observed on the 10 saved header sets and 7 verifier re-probes (the `limit=10000` page's headers were not saved); a 429 was never triggered, so headers sent with a 429 are unknown |
| NL7 | Supported today: `/registry/_changes` (`since`, `limit`, `descending`, `doc_ids`, `last-event-id`), `/registry/_all_docs` GET/POST (`startkey`/`endkey`/`key`/`keys`/`descending`/`inclusive_end`/`limit`), root; `include_docs`, `skip` and streaming removed; `limit` default 1000, max 10000 | **VERIFIED** | migration guide excerpt (wording re-checked by the verifier); `limit=10000` -> 200 here; `limit=10001` -> 400 re-probed by the verifier (`replicate_all_docs_limit3.txt`) |
| NL8 | Unprefixed `/_all_docs`, `/_changes` behave the same as `/registry/...` | **VERIFIED** | the same query on both path forms returned byte-identical bodies (verifier re-probe in `replicate_all_docs_limit3.txt` and `replicate_changes_limit3.txt`); staff reply 2025-07-10 for `_changes` |
| NL9 | `startkey` paging works; scoped names are listed as unencoded `@scope/name` ids | **VERIFIED** | `replicate_all_docs_startkey.txt`, `replicate_all_docs_startkey_scoped.txt` |
| NL10 | `POST _all_docs {"keys":[...]}` returns only the keys that exist, sorted by id (not input order); unknown keys are silently omitted | **VERIFIED** | `replicate_all_docs_post_keys.txt` (one fake name only) |
| NL11 | Maximum number of `keys` per `POST _all_docs` | **UNVERIFIED** | not documented in the guide and not tested |
| NL12 | One `limit=10000` page is about 321 KB gzip / about 1.0 MB decoded and took about 1 s | **VERIFIED** | `replicate_all_docs_limit10000_summary.json` |
| NL13 | A full name walk takes about 474 requests and about 150 MB gzip | **UNVERIFIED** | arithmetic from NL12 and `total_rows`; no full walk was run. Owner check: loop `GET /registry/_all_docs?limit=10000&startkey=<JSON last id>` (skip the first row of each later page) until fewer than 10000 rows, summing bytes |
| NL14 | `https://registry.npmjs.org/` root returns `{}` (no `doc_count` or statistics) with `Cache-Control: public, immutable, max-age=31557600` | **VERIFIED** | `registry_root.txt` |
| NL15 | A total **id count** for the replicate database is available in one request (`doc_count` on `/` or `/registry/`) and matches `_all_docs.total_rows` read at the same moment | **VERIFIED** | section 5: equal on three occasions today (4,738,438; 4,738,442; 4,738,476), 1 apart in npm.md §7. Reworded by the verifier: whether this count equals the number of live npm packages is NL17 (UNVERIFIED), so it is not called a "complete package count" |
| NL16 | An npm endpoint returns **all names** in one or a few requests | **UNVERIFIED** | none found: registry root is `{}`, `/-/all` is 404 (npm.md), `_all_docs` is capped at 10,000 rows per request; the guide lists no other endpoint |
| NL17 | `doc_count` / `total_rows` counts only live, installable packages (excludes deleted, unpublished or security-removed packages) | **UNVERIFIED** | not tested. Indirect evidence against assuming it: the 2025-07 report of about 27k feed ids returning 404 at the registry. `_changes` marks deletions, but whether `_all_docs` lists them was not tested, because the rules allow probes only with well-known or fake names. Owner check: take an id with `"deleted":true` from `GET /registry/_changes?limit=100`, then `POST /registry/_all_docs` with `{"keys":["<that id>"]}` and `GET https://registry.npmjs.org/<that id>` |
| NL18 | npm publishes numeric request-rate limits for `replicate.npmjs.com` | **UNVERIFIED** | none in the guide or changelogs; the only numeric line is the Terms' 5 M requests/month across npm Services (NL20) |
| NL19 | The 2025 migration guide is still the current specification (no later official change to replicate) | **UNVERIFIED** | no change found in three searches or on the discussion page; absence is not proof. Owner check: browse https://github.blog/changelog/label/npm/ for 2025-05..2026-12 |
| NL20 | npm Open Source Terms (updated 2022-03-10) permit replicating Public Registry data via Public APIs, forbid automating the website, and draw a line at 5,000,000 requests per month per person or organization ("under no circumstances ... remotely reasonable") | **VERIFIED** | `doc_open_source_terms_excerpt.txt` (HTML and `.mdx`; wording re-checked by the verifier). The Terms' scope names `www.npmjs.com` and `registry.npmjs.org`; `replicate.npmjs.com` is not named, so applying them to replicate relies on its being a publicly documented npm API under "npm Services" |
| NL21 | 2019 npm blog: "Up to five million requests to the registry per month are considered acceptable" | **VERIFIED** | `doc_npm_blog_2019_acceptable_use_excerpt.txt`; the current Terms word the same number more strictly |
| NL22 | Replication still gives "a full copy of all metadata" (crawler policy) | **UNVERIFIED** | out of date: `include_docs` was removed and replicate serves no documents (guide), so only names and revisions are available |
| NL23 | `npm/registry-follower-tutorial` is current guidance | **UNVERIFIED** | false today: archived, last push 2020-07-17, relies on the removed `include_docs` and streaming (`doc_follower_tutorial_status.txt`) |
| NL24 | `_changes` sequence numbers are opaque and need not increase monotonically | **VERIFIED** | changelog 2021-09-08 |
| NL25 | Old (pre-2025-05-29) replication endpoints and the `npm-replication-opt-in` header no longer matter; all traffic is served by the new API | **VERIFIED** | changelogs 2025-02-27 and 2025-04-22; probes without the header succeed |

## Consequences for ADR 0004

1. **A complete name list is possible but takes many requests.** The only official source for every npm name today is `GET https://replicate.npmjs.com/registry/_all_docs?limit=10000`, paged with `startkey`. That is about 474 requests, about 150 MB gzip and roughly 8 minutes at 1 request/s (NL7, NL9, NL12, NL13). The terms allow it: replicating through Public APIs is permitted, and 474 requests is far below the 5 M/month line (NL20). There is no one-request or few-request listing (NL16), and the registry root no longer reports counts (NL14). The ADR's npm row ("No single-request listing exists ... Snapshot is partial") stays correct as written. A one-off or periodic full `_all_docs` walk is an option for `export-snapshot` if the project wants a near-complete npm snapshot. It would be tagged `completeness: near-complete (replicate _all_docs, <taken_at>, <update_seq>)` rather than `complete`, because of NL17.
2. **Incremental updates** go through `_changes?since=<update_seq at walk start>&limit=10000`: apply `deleted:true` as removals, and treat `seq` as opaque (NL4, NL24). Note `update_seq` from the root before the walk starts.
3. **Batch existence pre-check.** `POST _all_docs` with `keys` reports which names exist in replicate and silently drops unknown ones, in sorted order (NL10). It can pre-filter candidates, but code must match results by `id`, not by position, and must not treat absence as proof of non-existence. The registry packument stays authoritative (ADR row "Existence"), because the replicate and registry sets have diverged before (NL17). The key-count limit is unknown (NL11).
4. **Denominator for estimated coverage.** Use `doc_count` from `GET /registry/` (uncached, `cf-cache-status: DYNAMIC`) rather than the edge-cached root `/` (which lagged by a few sequence numbers in the verifier re-probe), read at snapshot time, and store it in the manifest together with `update_seq` and `taken_at`. Value observed for this ADR: **`doc_count = 4,738,438` at 2026-12-17T03:33:46Z** (`update_seq 153279081`, from the cached root; the uncached `/registry/` gave 4,738,442 at 03:35:31Z and 4,738,476 at 03:40:34Z). It grows by about 1,200 per 9 h (section 5). Report coverage as `snapshot_names / doc_count`, labelled "estimated": whether `doc_count` excludes deleted or unpublished packages is UNVERIFIED (NL17), so the share is approximate in either direction.
5. **Operational.** Send a descriptive User-Agent, keep requests sequential, handle `429`/`403` with backoff (no rate-limit headers are sent, NL6; a Cloudflare block of programmatic clients happened in 2025-09), and cache: GET responses on `/`, `_all_docs` and `_changes` carry `max-age=14400` and no ETag, so revalidation is time-based only (`GET /registry/` and `POST _all_docs` are uncached). Because pages can come from a Cloudflare cache up to 4 h old, a walk may mix page ages; the `_changes?since=<update_seq read before the walk>` catch-up covers that.
6. **Do not use** the crawler policy's "full copy of all metadata via replication" or the archived follower tutorial as design references (NL22, NL23).
