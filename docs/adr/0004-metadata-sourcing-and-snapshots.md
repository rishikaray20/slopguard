# ADR 0004 — Metadata sourcing and snapshot policy

Status: accepted (2026-12-17). Evidence: docs/verification/{pypi,npm,osv,popularity,npm-search}.md.

## Sources (one request per unique (ecosystem, name) per TTL)
| Need | PyPI | npm |
|---|---|---|
| Existence + release history | `GET /pypi/<normalised>/json`: `releases[*][*].upload_time_iso_8601`, minimum over files, since key order is not chronological. Maintainers come from `ownership.roles[].user`. | Full packument `GET /<@scope%2Fname>`: `time.created`, `time[<version>]`, `maintainers[]`. The abbreviated document has no `time`, so it cannot be used. |
| All names | `GET /simple/` with `Accept: application/vnd.pypi.simple.v1+json`: **one request**, about 969k display names (normalised client-side), 10.5 MB gzip. Snapshot is **complete**. | No single-request listing exists (`/-/all` returns 404; `_all_docs` is paginated, 10k per page, about 474 pages). Snapshot is **partial** (popularity seeds plus names seen); absence never means "not found". |
| Downloads | top-15,000 dump (30-day counts), so names outside it have no count | `api.npmjs.org/downloads/point/last-week/<a,b,...>`: bulk of 128 unscoped names; scoped names one at a time |
| Popularity | `https://hugovk.dev/top-pypi-packages/top-pypi-packages.min.json` | registry search pages (`/-/v1/search`, size 250) carrying `downloads.weekly` |
| Malicious | OSV `querybatch`, package-only queries, keep ids starting `MAL-` | same |

The JSON API's `releases` key is deprecated upstream. If it disappears, the PyPI summariser falls back to `urls` (latest release only); age then becomes a lower bound. The planned migration is to `/simple/<name>/` (PEP 700 `upload-time`) with filename-to-version mapping (DEFERRED refinement).

## Caching
TTL 24 h for found documents (revalidated with ETag; PyPI ETags vary by encoding, so the client always sends `Accept-Encoding: gzip`), 1 h for not-found answers, 6 h for OSV. All lookups go through `HttpFetcher`, which de-duplicates concurrent identical requests.

## Snapshot policy
- A snapshot is dated (`taken_at`, UTC) and tagged with its source and completeness. `slopguard snapshot export` writes `snapshot-<eco>-<date>.txt.gz` (sorted, gzip `mtime=0` for reproducible bytes) plus a manifest with the sha256. Snapshots are public registry data and ship with the dataset (ADR 0007).
- Point-in-time features: classification and evaluation use `PackageHistory.as_of(t)`, which drops releases and creation times after `t`. Labels use the model release date from verified config. Nothing from after the snapshot is used.
