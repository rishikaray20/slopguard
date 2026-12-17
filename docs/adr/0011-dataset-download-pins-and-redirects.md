# ADR 0011: Dataset downloads: pinned digests and per-source redirect allow-lists

- Status: accepted
- Date: 2026-12-17
- Amends: [ADR 0007](0007-dataset-release-and-withholding.md), decision 4

## Context

`slopbench dataset-fetch` downloaded a bundle's own `MANIFEST.json` and checked the other files
against it. The trust anchor was therefore the server: whoever controls the host controls the
digests. It also used the shared HTTP fetcher, which refuses every redirect to another host.

The natural place to publish the bundle is a GitHub release. A release download
(`https://github.com/<o>/<r>/releases/download/<tag>/<name>`) answers `302` to
`https://release-assets.githubusercontent.com/github-production-release-asset/<repo-id>/<uuid>`
plus a signed query string (`sig`, `jwt`, `se`, ...) that grants read access for up to about an
hour. The final host also answers plain http, ignores credentials, and always says
`Content-Type: application/octet-stream`. These facts were probed and verified in
[docs/verification/github-release-downloads.md](../verification/github-release-downloads.md)
(GR1-GR15).

## Decision

1. **The trust anchor is in the repository.** `config/dataset-pins.json` lists releases by name.
   Each release has an https `base_url` (a directory; no credentials, query or fragment) and, for
   each of the five bundle files (`DATASET.md`, `MANIFEST.json`, `labelled-summary.json`,
   `metrics.json`, `report.md`), its size in bytes and its sha256. A release must pin exactly
   those files. The committed file has an empty `releases` table until the owner publishes a
   bundle (DEFERRED D15); until then `dataset-fetch` refuses with "no dataset release is pinned
   yet".
2. **A file is accepted only if its size and then its sha256 equal the pin.** Nothing the server
   says is trusted: not its `MANIFEST.json` (which is itself pinned and checked like any other
   file), not `Content-Type`, not `ETag`. Each file is capped at 8 MiB while streaming. Any
   mismatch aborts the whole fetch before anything is written.
3. **`slopbench dataset-pin`** reads a bundle made by `dataset-export`, hashes the files on disk,
   checks the URL shape, and adds or replaces the release in the pins file. The owner reviews the
   diff and commits it.
4. **Redirects are allowed per source, by exact host, injected by the composition root.**
   `HttpFetcher` takes a `RedirectPolicy` (constructor injection). The default allows the same
   scheme, host and port only, so every other caller keeps the old behaviour. The dataset
   composition root (`slopbench/bootstrap/dataset.py`, table `SOURCES`) picks the policy from the
   pinned `base_url`'s host:
   - `github.com`: the URL must have the shape `/<owner>/<repo>/releases/download/<tag>/` (a
     pinned tag; `latest` would break the pin at the next release). Redirects may also lead to
     exactly `release-assets.githubusercontent.com`, port 443. No wildcard: the wider
     `*.githubusercontent.com` also serves user content. `objects.githubusercontent.com` and
     `github-releases.githubusercontent.com` are not allowed (not seen in today's chains, GR14);
     if GitHub moves the assets, downloads fail closed and the verification is redone.
   - Any other https host: redirects to itself only.
   An allowed host cannot redirect onwards to a host that is not allowed (for example back to
   `github.com`).
5. **Every hop is checked.** The target must be https (no downgrade, GR11), credential-free, and
   either the same origin or an allowed host. At most `MAX_REDIRECTS` (3) redirects: a tagged
   download needs 1, a `latest` link 2 (GR6).
6. **No credentials cross hosts.** When a hop leaves the current origin, every request header
   except `Accept`, `Accept-Encoding` and `User-Agent` is dropped (so `Authorization`, `Cookie`,
   API keys and conditional headers never follow). The shared client stores no cookies at all,
   so a `Set-Cookie` on one hop (GitHub sets three on `latest` links) is never sent anywhere.
   None of the hops needs credentials (GR4).
7. **The signed query is never logged, persisted or put in an error.** The fetcher logs and
   reports scheme, host and path only (`safe_url`). The dataset composition root raises the
   `httpx`, `httpcore`, `h2` and `hpack` loggers to WARNING, because they log full request URLs
   and header blocks at INFO and DEBUG. The signed URL is followed at once and never cached;
   every retry starts again from the `github.com` URL.

## Consequences

- D15 no longer needs a host that serves files directly: a GitHub release works. Publishing stays
  an owner step: `dataset-export`, review, upload the five files as release assets of a tag,
  `dataset-pin`, commit the pins file.
- A bundle can no longer change after it is pinned. Fixing a bundle means a new tag and a new pin.
- Adding a mirror means adding its pin; adding a redirecting source means adding a `SOURCES` row
  with its verified redirect hosts and a test.
- The API asset endpoint (`api.github.com/.../releases/assets/<id>`) is not used: it costs the
  unauthenticated 60/hour quota and may answer `200` or `302` (GR7, GR8).
- The Releases API also exposes a sha256 `digest` per asset (GR13). It can cross-check a pin by
  hand; the downloader does not call the API.
