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
| `popularity=1.0` weighting still affects ranking | UNVERIFIED (results look popularity-ordered, but the parameter's effect was not isolated; probe in DEFERRED D19) |
| npm publishes an official "top N packages" list | UNVERIFIED (none found; the index is seeded from search results plus bulk downloads; re-check in DEFERRED D19) |
