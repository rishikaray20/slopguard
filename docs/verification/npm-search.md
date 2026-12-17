# npm search API (popularity seed for the npm index)

Probed 2026-12-17 by the build session (curl, `User-Agent: slopguard-verification/0.1`).

Sources: https://github.com/npm/registry/blob/main/docs/REGISTRY-API.md#get-v1search (documented contract); probe `GET https://registry.npmjs.org/-/v1/search?text=keywords:framework&size=3&popularity=1.0`.

Observations:
- `200`, `Content-Type: application/json`, `Cache-Control: max-age=300`, no ETag.
- Shape: `{"objects":[{"downloads":{"monthly":N,"weekly":N},"dependents":"N","updated":..., "searchScore":..., "package":{"name","version","description","maintainers":[...],...},"score":...,"flags":...}], "total": N, "time": ...}`.
- `objects[].downloads.weekly` is present, so one search page (250 results) gives names together with weekly downloads.
- `size=250` returns 250 objects; `size=251` returned `200` (the server clamps; the cap above 250 was not confirmed).
- Fixture: `fixtures/npm/search_sample.json` (maintainer emails redacted).

Verdicts:
| Claim | Verdict |
|---|---|
| `/-/v1/search` returns `objects[].package.name` and `objects[].downloads.weekly` | VERIFIED |
| Max page size 250 | VERIFIED (documented; 251 not rejected, so treat 250 as the cap) |
| `popularity=1.0` weighting still affects ranking | UNVERIFIED (re-checked 2026-12-17: tested and false. Results with and without it, and with `popularity=0.0&quality=1.0&maintenance=0.0`, are identical; see below) |
| npm publishes an official "top N packages" list | UNVERIFIED (re-checked 2026-12-17: none found in npm docs, the registry API docs or the GitHub changelog; `npmjs.com/browse/depended` returns 403 to scripts) |

## Re-check 2026-12-17 (DEFERRED D19): `popularity` weighting, scoped downloads, official top-N list

Client: `curl -sS --max-time 20 -A "slopguard-verification/0.1"`. No contact address was sent.

Sources:
- `GET https://registry.npmjs.org/-/v1/search?text=keywords:framework&size=250` (A), the same with `&popularity=1.0` (B), and with `&popularity=0.0&quality=1.0&maintenance=0.0` (C).
- https://raw.githubusercontent.com/npm/registry/main/docs/REGISTRY-API.md (`/-/v1/search` parameters).
- https://github.blog/changelog/2024-12-03-announcing-npms-new-simplified-search-experience-ga/ (`datePublished` 2024-12-03T15:40:49Z).
- `GET https://api.npmjs.org/downloads/point/last-week/@types%2Fnode`, `.../@types/node` and `.../%40types%2Fnode`.
- `GET https://www.npmjs.com/browse/depended`; the npm/documentation repository tree (`GET https://api.github.com/repos/npm/documentation/git/trees/main?recursive=1`); WebSearch restricted to docs.npmjs.com, blog.npmjs.org, github.blog and npmjs.com.

### `popularity=1.0`

- A, B and C all returned `200`, `Cache-Control: max-age=300`, `total` 39184 and 250 objects.
- **The name lists are identical and in the same order** (A==B and A==C; overlap 250/250). The summed `downloads.weekly` is the same for all three: **1,169,153,594**.
- First 20 (same for A and B): vite, express, hono, preact, next, connect, vitefu, fastify, socket.io-client, @nestjs/common, socket.io, @nestjs/core, @envelop/core, koa, quill, bootstrap, svelte, swiper, antd, @mastra/core.
- `searchScore` differs only in the 5th decimal (A 55.297806, B 55.297886 for the first hit). Every one of the 250 objects has `score.detail = {"popularity": 1, "quality": 1, "maintenance": 1}`. The order is not strictly by `downloads.weekly` either.
- REGISTRY-API.md still documents `quality`/`popularity`/`maintenance` as weights. The GitHub changelog of 2024-12-03 says the new npm search removed "vague options - i.e. popularity, quality, maintenance". The probe matches that: the weights no longer change the results.
- **Implication:** sending `popularity=1.0` in `fetch_npm_popular` (`packages/slopguard/src/slopguard/adapters/popularity/sources.py`) has no effect, and D19 says to drop it. Ranks are computed locally from `downloads.weekly`, so the seed set does not change. (This file only records the fact; the code was not changed here.)
- Fixtures: `fixtures/npm-search/search_framework_default.json`, `fixtures/npm-search/search_framework_popularity1.json` (trimmed to name, `downloads.weekly`, `searchScore`, `score`), `fixtures/npm-search/popularity_param_comparison.txt`.

### Scoped package names in the point-downloads API

- All three forms returned **`200`** with the same body: `@types%2Fnode`, `@types/node` and `%40types%2Fnode` all gave `{"downloads":745201952,"start":"2026-12-09","end":"2026-12-15","package":"@types/node"}` (`Cache-Control: public, max-age=300`).
- **Implication (D19):** the point endpoint accepts the encoded scoped form, so `NpmDownloadStats._url` can use `PackageName.url_component()`. The bulk endpoint still rejects scoped names (npm.md N11).
- Fixture: `fixtures/npm-search/downloads_point_scoped.txt`.

### Official top-N list

- `https://www.npmjs.com/browse/depended` returned **403** (Cloudflare "Attention Required!") to curl, and also to WebFetch.
- The npm/documentation repository tree (1,126 paths) has no page about popular, depended-upon or top packages. REGISTRY-API.md documents no top-N endpoint. The domain-restricted WebSearch found only npm search pages and third-party packages.
- Fixture: `fixtures/npm-search/official_top_list_search.txt`.

| ID | Claim | Verdict | Notes |
|---|---|---|---|
| NS-pop | `popularity=1.0` weighting still affects ranking | **UNVERIFIED** | Tested and false: identical names, order and summed weekly downloads with and without it, and with the opposite weights. `score.detail` is constant 1/1/1 |
| NS-top | npm publishes an official "top N packages" list | **UNVERIFIED** | None found in npm docs, the registry API docs or the GitHub changelog. `npmjs.com/browse/depended` (a website view, not an API) is blocked for scripts (403). Owner: open it in a browser to see whether it still exists |
| NS-dl | `api.npmjs.org/downloads/point/<period>/@scope%2Fname` works for scoped packages (and so does unencoded `@scope/name`) | **VERIFIED** | `200`, same body for `@types%2Fnode`, `@types/node`, `%40types%2Fnode` |


Verifier re-check (2026-12-17, independent pass): A, B and C were re-fetched. Again 250 objects each, `total` 39184, identical order (A==B, A==C), and a summed `downloads.weekly` of 1,169,153,594 for each. All 250 objects have `score.detail` 1/1/1. The three point-download URLs again returned `200` with the same `@types/node` body. `npmjs.com/browse/depended` returned 403 (Cloudflare "Just a moment..."). The npm/documentation tree has 1,126 paths, is not truncated, and has no top-N page. REGISTRY-API.md (lines 125-130) still documents the `quality`/`popularity`/`maintenance` weights. The github.blog changelog URL now redirects (301) to blog.github.com. It still has `datePublished` 2024-12-03T15:40:49.000Z and the quoted sentence; the original uses an en dash in "options – i.e.", while the fixture uses a hyphen. NS-dl stays VERIFIED. NS-pop and NS-top stay UNVERIFIED.
