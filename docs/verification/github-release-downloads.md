# Verification: GitHub release asset download redirects

- Probed: 2026-12-17 (local date; 03:33-03:37 UTC by the `Date` headers). Client: `curl 8.15.0` (Schannel), `-sS --max-time 20`, TLS verification on, `User-Agent: slopguard-verification/0.1`, no token, no cookies sent.
- Method: no `-L`. Each hop was requested by hand with `HEAD` (`curl -I`), the `Location` header was read, and the next hop was requested, up to 5 hops. The raw headers stayed in a scratch directory outside the repository and were deleted after the redacted fixtures were written. The signed query strings were never printed or saved.
- Read first: [github-actions.md](github-actions.md) section 9 (gitleaks checksum download, where `curl -L` was seen to land on `release-assets.githubusercontent.com`) and `DEFERRED.md` item D15 (the aggregate dataset cannot be served from a GitHub release while `dataset-fetch` refuses cross-host redirects).
- Fixtures: `docs/verification/fixtures/github-release-downloads/`

## Sources

Live endpoints (probed):
- `https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_checksums.txt`
- `https://github.com/astral-sh/uv/releases/download/0.13.16/uv-installer.sh` (the asset exists; listed by `GET https://api.github.com/repos/astral-sh/uv/releases/tags/0.13.16`)
- `https://github.com/astral-sh/uv/releases/latest/download/uv-installer.sh`
- `https://api.github.com/repos/astral-sh/uv/releases/assets/888527388` (the API `url` of `uv-installer.sh` 0.13.16), with and without `Accept: application/octet-stream`
- `http://release-assets.githubusercontent.com/<blob path>` (plain http, no query string)
- `https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/zz-slopguard-probe-404` (missing asset)
- `GET https://api.github.com/repos/gitleaks/gitleaks/releases/tags/v8.30.1`, `GET https://api.github.com/repos/astral-sh/uv/releases/tags/0.13.16`, `GET https://api.github.com/meta`

Official docs (fetched as Markdown through `https://docs.github.com/api/article/body?pathname=<path>`, all HTTP 200):
- "REST API endpoints for release assets", `/en/rest/releases/assets`
- "Self-hosted runners reference", `/en/actions/reference/runners/self-hosted-runners` (section "Accessible domains by function")
- "Linking to releases", `/en/repositories/releasing-projects-on-github/linking-to-releases`
- "About GitHub's IP addresses", `/en/authentication/keeping-your-account-and-data-secure/about-githubs-ip-addresses` (points to the Meta API)
- "Troubleshooting connectivity problems", `/en/get-started/using-github/troubleshooting-connectivity-problems`, and "Allowing access to GitHub's services from a restricted network". Neither names a release asset host; both only point to the IP page and the Meta API. No fixture was saved for them.
- GitHub Changelog, 2025-06-03, "Releases now expose digests for release assets": `https://github.blog/changelog/2025-06-03-releases-now-expose-digests-for-release-assets/` (301 to `blog.github.com`, then 200)

Web searches (WebSearch tool): `github changelog release-assets.githubusercontent.com release asset downloads new domain` and `"release-assets.githubusercontent.com" site:github.blog OR site:docs.github.com`. Neither found a changelog entry that announces the `release-assets.githubusercontent.com` host (see GR10).

## Fixtures (`fixtures/github-release-downloads/`)

| File | Content | Trimmed? |
|---|---|---|
| `hops_gitleaks_checksums.txt` | Every hop for the gitleaks checksums asset (HEAD), hop 1 again with GET, hop 2 with a fake `Authorization` header | Location query strings redacted, CSP header omitted |
| `hops_uv_installer.txt` | Every hop for `uv-installer.sh` 0.13.16 | same |
| `hops_latest_download.txt` | Every hop for `/releases/latest/download/uv-installer.sh` | same; `Set-Cookie` values redacted |
| `hops_api_asset.txt` | API asset URL with `Accept: application/octet-stream` (both hops), and without that header | same |
| `probes_scheme_unsigned_missing.txt` | Plain `http://` to the final host; `https://` to the final host without the signed query; missing asset name | same |
| `reverify_expiry_api_get.txt` | Verifier re-probe at 03:40 UTC: derived values of the signed query (remaining validity, `ske - skt`, `sp`/`sr`/`spr`), repeat-request comparison, API asset `GET` (not `HEAD`), `latest`, 404 and plain-http re-checks | Derived values only; no query value except the `sp`/`sr`/`spr` flags |
| `release_assets_trimmed.json` | Selected assets (id, name, size, content_type, digest, URLs) of uv 0.13.16 and gitleaks v8.30.1 | Yes; `_slopguard_note`; uploader objects removed |
| `meta_domains.json` | The `domains` object of `GET https://api.github.com/meta` | Yes; IP ranges removed (full body 226,778 bytes) |
| `ghdocs_rest-releases-assets.md` | "Get a release asset" section | Excerpt, lines 1-45 |
| `ghdocs_self-hosted-runners-domains.md` | "Accessible domains by function" | Excerpt |
| `ghdocs_linking-to-releases.md`, `ghdocs_about-githubs-ip-addresses.md` | Full article bodies | No |
| `changelog_2025-06-03_release-asset-digests.txt` | Article text of the digests changelog | Text extracted from HTML |

## Observations

### 1. Asset download URL (`browser_download_url`)

gitleaks `v8.30.1`, `gitleaks_8.30.1_checksums.txt` (API asset id 378333193, size 999):

| Hop | Request | Status | Scheme / host | Location target | Signed query? |
|---|---|---|---|---|---|
| 1 | `HEAD https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_checksums.txt` | `302 Found`, `Content-Length: 0`, `Cache-Control: no-cache`, `Server: github.com`, HSTS `max-age=31536000; includeSubdomains; preload` | https / `github.com` | `https://release-assets.githubusercontent.com/github-production-release-asset/119190187/b99b0689-ddf4-4162-9ddb-184c0ef8282e?<redacted>` | yes |
| 2 | `HEAD <Location>`, no `Authorization`, no cookies | `200 OK` | https / `release-assets.githubusercontent.com` | none (final) | n/a |

Final hop headers: `Content-Type: application/octet-stream`, `Content-Length: 999`, `Content-Disposition: attachment; filename=gitleaks_8.30.1_checksums.txt`, `ETag: "0x8DE86EFF1B096F0"`, `Last-Modified: Sat, 21 Mar 2026 02:17:04 GMT`, `Accept-Ranges: bytes`, `Server: Windows-Azure-Blob/1.0 Microsoft-HTTPAPI/2.0`, `x-ms-blob-type: BlockBlob`, `Via: 1.1 varnish, 1.1 varnish`, `X-Cache: HIT, HIT`. No `Strict-Transport-Security` header on this host.

The same hop 1 with `GET` (no `-L`) gave the same `302` with an empty body (`size_download=0`) and the same `Location` host and path.

uv `0.13.16`, `uv-installer.sh` (asset id 888527388, API size 71,308, API `content_type: application/x-shellscript`): the same two hops. Hop 1 was `302` from `github.com` to `https://release-assets.githubusercontent.com/github-production-release-asset/699532645/d183444d-8e2f-4f19-99a4-6f7fb14aa09b?<redacted>`. Hop 2 was `200`, `Content-Type: application/octet-stream`, `Content-Length: 71308`, `Content-Disposition: attachment; filename=uv-installer.sh`.

The path is `/github-production-release-asset/<repository id>/<uuid>`. 119190187 and 699532645 are the repository ids, one per repository.

### 2. Signed query parameters (names only)

The `Location` of every redirect into `release-assets.githubusercontent.com` carried a query string. Its parameter names were the same in all four chains:

`jwt, response-content-disposition, response-content-type, rscd, rsct, se, sig, ske, skoid, sks, skt, sktid, skv, sp, spr, sr, sv`

The names match the parameter names of an Azure Blob user-delegation SAS (`sig`, `se`, `skoid`, ...), and the final `Server` header is `Windows-Azure-Blob`. This was not checked against Azure's documentation. There is also a separate `jwt` parameter. `sig` and `jwt` are credentials: anyone who holds the full URL can fetch the object until it expires.

The values were checked by a script that printed derived numbers only:
- First pass (not saved as a fixture, so not used as evidence): `se` (expiry) was 3,405 s after the moment of the check, about 1-2 minutes after the `302`; `ske - skt` = 3,602 s.
- Verifier re-probe (`reverify_expiry_api_get.txt`, 03:40 UTC), remaining validity = `se` minus the `Date` of the `302` that issued the URL: gitleaks 3,400 s, uv `browser_download_url` 3,088 s, uv API asset URL 3,152 s (51-57 minutes). `ske - skt` (signing-key lifetime, not the URL lifetime) was 3,605, 3,636 and 3,625 s.
- A second request for the uv asset a few seconds later returned the **identical** `Location`, signed query included. GitHub therefore hands out a cached signed URL, so the remaining validity at issue time can be less than an hour; it was never more than about one hour.
- `sp` was `r` (read) in the 3 URLs re-checked, `sr` is `b` (blob), `spr` (allowed protocol) is `https`.

### 3. Authorization

- No hop needed `Authorization` or a cookie. All final hops returned `200` to anonymous requests.
- With the fake header `Authorization: Bearer zz-slopguard-not-a-token` on hop 2, `HEAD` and `GET` still returned `200`. The `GET` body (999 bytes) had sha256 `061476c21adaf5441516f96f185c1a4706a83cd6329b9b38762271b3d4a52fae`, identical to `fixtures/github-actions/gitleaks_8.30.1_checksums.txt` and to the API `digest`. That GET downloaded the small checksums file, which is already a fixture. No other body was downloaded. The response was a cache HIT, so this does not show what the origin does with a stray `Authorization` header.
- curl does not forward `Authorization` across hosts unless `--location-trusted` is used. That was not exercised, because no credentials were used.

### 4. `/releases/latest/download/<name>`

| Hop | Status | Host | Location |
|---|---|---|---|
| 1 | `302` | `github.com` | `https://github.com/astral-sh/uv/releases/download/0.13.17/uv-installer.sh` (same host, no query) |
| 2 | `302` | `github.com` | `https://release-assets.githubusercontent.com/github-production-release-asset/699532645/b8a78008-...?<redacted>` (same 17 parameter names) |
| 3 | `200`, `application/octet-stream`, `Content-Length: 71308` | `release-assets.githubusercontent.com` | none |

Hop 1 also set three cookies (`_gh_sess`, `_octo`, `logged_in`); their values are redacted. "latest" was 0.13.17 at probe time, not the locally installed 0.13.16.

### 5. API asset endpoint

- `HEAD https://api.github.com/repos/astral-sh/uv/releases/assets/888527388` with `Accept: application/octet-stream` and no token returned `302 Found`, `Content-Length: 0`, `x-github-api-version-selected: 2022-11-28`. `Location` was `https://release-assets.githubusercontent.com/github-production-release-asset/699532645/d183444d-8e2f-4f19-99a4-6f7fb14aa09b?<redacted>`, the same blob path as the `browser_download_url` chain, with the same 17 parameter names. Hop 2 returned `200`, `application/octet-stream`, `Content-Length: 71308`.
- The API call counts against the unauthenticated core rate limit: `X-RateLimit-Limit: 60`, `X-RateLimit-Resource: core`. The `browser_download_url` on `github.com` sent no rate-limit headers.
- Without the octet-stream `Accept` header, the same URL returned `200`, `application/json; charset=utf-8`, `X-GitHub-Media-Type: github.v3; format=json` (asset metadata, no redirect).
- Docs (`ghdocs_rest-releases-assets.md`): "set the Accept header of the request to application/octet-stream. The API will either redirect the client to the location, or stream it directly if possible. API clients should handle both a 200 or 302 response." Only `302` was observed.

### 6. Domains in GitHub's docs and the Meta API

- Self-hosted runners reference, "Accessible domains by function": **"Needed for downloading release assets:"** `release-assets.githubusercontent.com`. Under "Needed for runner version updates" it lists `objects.githubusercontent.com`, `objects-origin.githubusercontent.com`, `github-releases.githubusercontent.com` and `github-registry-files.githubusercontent.com`. Its note: "Some of the domains listed are configured using `CNAME` records ... the `CNAME` records might change in the future, and that only the domains listed will remain constant."
- `GET https://api.github.com/meta` (200): `domains.actions` contains `objects.githubusercontent.com`, `objects-origin.githubusercontent.com`, `github-releases.githubusercontent.com`, `github-registry-files.githubusercontent.com`, `release-assets.githubusercontent.com` and others. `domains.website` contains `*.githubusercontent.com`. "About GitHub's IP addresses" says the Meta list "is not intended to be an exhaustive list" and recommends not allowing by IP address.
- "Linking to releases": "To link directly to a download of your latest release asset that was manually uploaded, the suffix is `/releases/latest/download/asset-name.zip`."
- Changelog 2025-06-03: "GitHub now automatically computes and displays SHA256 checksums (digests) for all uploaded release assets. These digests are generated at upload time, immutable ..." and they are available from "The Releases REST API". The `digest` field is in `release_assets_trimmed.json`. For gitleaks it equals the sha256 of the downloaded checksums file.
- Redirect host seen today: only `release-assets.githubusercontent.com`, in all 4 chains. `objects.githubusercontent.com` and `github-releases.githubusercontent.com` were not seen.

### 7. Scheme on the final host

- The signed query itself restricts the protocol to https (`spr=https`, section 2), but the CDN in front of the blob store does not enforce it for cached objects:
- `HEAD http://release-assets.githubusercontent.com/github-production-release-asset/699532645/d183444d-8e2f-4f19-99a4-6f7fb14aa09b` (plain http, **no query string sent**, so nothing signed travelled in clear text) returned **`200 OK`** (re-checked at 03:40 UTC with the same result, `Age: 3708`), `Content-Length: 71308`, `Content-Type: application/octet-stream`, `X-Cache: HIT, HIT`. There was no redirect to https and no HSTS header. The host does not enforce https.
- `HEAD https://release-assets.githubusercontent.com/<same path>` without the signed query also returned `200` (cache HIT). Whether a cache miss needs the signature was not tested. Do not rely on unsigned access.

### 8. Missing asset

`HEAD https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/zz-slopguard-probe-404` returned `404 Not Found`, `Content-Type: text/plain; charset=utf-8`, `Content-Length: 9`, from `github.com`, with no redirect.

## Claims

| ID | Claim | Verdict | Notes |
|---|---|---|---|
| GR1 | A release `browser_download_url` (`https://github.com/<o>/<r>/releases/download/<tag>/<name>`) answers `302` with an empty body to `https://release-assets.githubusercontent.com/github-production-release-asset/<repo-id>/<uuid>?<signed>` | **VERIFIED** | gitleaks and uv, HEAD and GET; `hops_gitleaks_checksums.txt`, `hops_uv_installer.txt` |
| GR2 | The redirect target carries signed query parameters, with the names `jwt, response-content-disposition, response-content-type, rscd, rsct, se, sig, ske, skoid, sks, skt, sktid, skv, sp, spr, sr, sv` | **VERIFIED** | names only; same set in all 4 chains. Reading them as Azure SAS parameters is an inference, not checked against Azure docs |
| GR3 | The signed URL is valid for at most about one hour after the `302` that issues it | **VERIFIED** | `reverify_expiry_api_get.txt`: remaining validity at issue 3,400 / 3,088 / 3,152 s (3 URLs); a repeat request returned the identical cached URL, so the remaining time can be well under an hour. Observed, not a documented guarantee. (Corrected by the verifier: the first pass said "expires after about one hour" and its numbers were not saved in a fixture) |
| GR4 | No hop needs `Authorization` or cookies; the final host serves anonymous requests | **VERIFIED** | all final hops `200` without credentials; a fake `Authorization` was ignored (cache HIT) |
| GR5 | Final hop: `200`, `Content-Type: application/octet-stream` (whatever the API `content_type` says), `Content-Length` = API `size`, `Content-Disposition: attachment; filename=<name>`, `ETag`, `Accept-Ranges: bytes`, `Server: Windows-Azure-Blob/1.0` | **VERIFIED** | for the 2 assets observed (3 blobs incl. uv 0.13.17): 999 and 71,308 bytes; API types `text/plain; charset=utf-8` and `application/x-shellscript` |
| GR6 | Hop count: a tagged download is 1 redirect (2 requests); `/releases/latest/download/<name>` is 2 redirects (3 requests), the first same-host on `github.com` | **VERIFIED** | `hops_latest_download.txt` |
| GR7 | `GET /repos/<o>/<r>/releases/assets/<id>` with `Accept: application/octet-stream` and no token redirects (`302`) to the same `release-assets.githubusercontent.com` blob; without that header it returns JSON metadata | **VERIFIED** | `hops_api_asset.txt` (HEAD) and `reverify_expiry_api_get.txt` (GET: `302`, `size_download=0`; without the header `200` JSON); counts against the 60/h unauthenticated core limit |
| GR8 | The REST docs say the asset endpoint may answer `200` (streamed) or `302`, and clients must handle both | **VERIFIED** | docs quote; only `302` observed |
| GR9 | GitHub docs name `release-assets.githubusercontent.com` as the host "Needed for downloading release assets", and the Meta API `domains.actions` lists it | **VERIFIED** | `ghdocs_self-hosted-runners-domains.md`, `meta_domains.json` |
| GR10 | A GitHub changelog or blog post announces the move of release asset downloads to `release-assets.githubusercontent.com` (with a date) | **UNVERIFIED** | not found: two web searches; only the 2025-06-03 digests changelog came up. Owner: search `https://github.blog/changelog/?s=release+assets` and `https://github.com/orgs/community/discussions` for "release-assets.githubusercontent.com" |
| GR11 | The final host serves https only (plain http redirects or fails) | **UNVERIFIED** | false: `http://release-assets.githubusercontent.com/<path>` returned `200` with no redirect and no HSTS header (`probes_scheme_unsigned_missing.txt`, re-checked in `reverify_expiry_api_get.txt`), although the signed query says `spr=https`. Both were cache HITs. The client must enforce https itself |
| GR12 | A missing asset name returns `404` (`text/plain`) from `github.com` without a redirect | **VERIFIED** | `probes_scheme_unsigned_missing.txt` |
| GR13 | The Releases API exposes an immutable per-asset sha256 `digest`, and it matches the downloaded bytes | **VERIFIED** | changelog 2025-06-03; gitleaks checksums file sha256 equals `digest` |
| GR14 | `objects.githubusercontent.com` or `github-releases.githubusercontent.com` is still used as a release-asset redirect target | **UNVERIFIED** | not observed in 4 chains today; docs list them only under "runner version updates", and the Meta API lists them under `actions`. Owner: re-run the hop probe (Consequences, last item) on other repositories |
| GR15 | `/releases/latest/download/<asset-name>` is a documented link form | **VERIFIED** | "Linking to releases" + probe |

## Consequences for the dataset downloader

These are facts for whoever resolves D15. This file changes no code.

1. **Today's chain.** A GitHub-hosted bundle needs exactly one cross-host redirect: `github.com` (or `api.github.com`) to `release-assets.githubusercontent.com`. `dataset-fetch` uses the shared fetcher in `packages/slopguard/src/slopguard/adapters/http/fetcher.py`, which refuses any redirect whose (scheme, host, port) differs (`_same_origin`). So it cannot download a GitHub release asset as it stands. D15's "UNVERIFIED" premise is now VERIFIED (GR1).
2. **Exact allow-list if a GitHub release is used as the source.**
   - Start URL host: `github.com` only (`https://github.com/<owner>/<repo>/releases/download/<tag>/<name>`, pinned to a tag).
   - Allowed redirect target hosts: exactly `release-assets.githubusercontent.com`, scheme `https`, port 443. Use no wildcard such as `*.githubusercontent.com`; that domain also serves user content (raw files, avatars, user images).
   - The same-host `github.com` to `github.com` hop is needed only for `/releases/latest/download/`. Prefer a pinned tag, so the chain is 1 redirect and 2 requests. With `latest` it is 2 redirects and 3 requests. The current `MAX_REDIRECTS = 3` covers both.
   - If `api.github.com/.../releases/assets/<id>` is used instead, add `api.github.com` as a start host, and handle `200` as well as `302` (GR8). It uses the unauthenticated 60/hour quota, so the `github.com` URL is preferable.
   - Anything else, including `objects.githubusercontent.com` (GR14), should fail closed, and this file should be re-checked.
3. **Enforce https on every hop.** The final host also answers plain http (GR11). Reject a `Location` whose scheme is not `https`.
4. **Send no credentials or cookies.** None are needed (GR4). Drop `Authorization` and `Cookie` on the cross-host hop, and do not store the cookies `github.com` sets on `/releases/latest/download/`.
5. **Never log query strings.** The redirect `Location` holds `sig` and `jwt`, which grant access to the object for up to about an hour (GR2, GR3). GitHub may return the same cached signed URL to several requests, so a freshly received URL can have well under an hour left; follow it at once. Log only scheme, host and path, or only the host as the fetcher does now. This applies to log lines, exceptions, error messages and debug dumps. Never persist or cache the signed URL; request a fresh one from the `github.com` URL each time.
6. **Check content by hash, not by headers.** `Content-Type` is always `application/octet-stream` (GR5), so it says nothing about the file. Check `Content-Length` against the expected size, and check the sha256 against a value pinned in the repository (it can be cross-checked with the API `digest`, GR13). A `404` (`text/plain`, 9 bytes) means a wrong tag or asset name (GR12).
7. **Re-check command** (owner, read-only, prints no query values):
   `curl -sS --max-time 20 -A "slopguard-verification/0.1" -I https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_checksums.txt | grep -i '^location' | sed -E 's/\?.*/?<redacted>/'`

## Verifier pass (2026-12-17, 03:40 UTC)

An independent verifier re-read every fixture, re-fetched the docs pages behind GR8, GR9 and GR15 and the 2025-06-03 changelog (all `200`, quoted text present), recomputed the sha256 of `fixtures/github-actions/gitleaks_8.30.1_checksums.txt` (equals the API `digest`, GR13), and re-ran the cheap header probes. Results are in `reverify_expiry_api_get.txt`.

- GR3 reworded and re-evidenced: the first-pass numbers were not in any fixture. The re-probe found 51-57 minutes of remaining validity at issue time and showed that repeat requests get the identical cached URL.
- GR7: the fixture used `HEAD`; the re-probe confirmed the same with `GET` (`302`, empty body).
- GR2: `sp` was `r` in all re-checked URLs (the first pass said "`r` or `rl`"; `rl` was not seen again). `spr=https` added.
- All other rows were supported by their fixtures as written. No fixture contains a signed query value (`sig=`, `jwt=` and JWT-looking `eyJ` strings: no match), a cookie value, a token or personal data. No package was installed; the only body downloaded was the 999-byte checksums file already disclosed in section 3.
