# Popularity dataset (top PyPI packages) verification

Probed: 2026-12-17. Client: `curl 8.15.0`, `-sS -m 20`, TLS verification on, `User-Agent: slopguard-verification/0.1`.

## Sources

- https://hugovk.github.io/top-pypi-packages/ (old URL, now a redirect)
- https://hugovk.dev/top-pypi-packages/ (current landing page)
- https://github.com/hugovk/top-pypi-packages (repo, linked from the landing page)

Probed endpoints:
- `GET https://hugovk.github.io/top-pypi-packages/` -> `301`
- `GET https://hugovk.dev/top-pypi-packages/`
- `GET https://hugovk.dev/top-pypi-packages/top-pypi-packages.min.json` (with `Accept-Encoding: gzip`)
- `HEAD https://hugovk.github.io/top-pypi-packages/top-pypi-packages-30-days.min.json` (legacy file name)
- `HEAD https://hugovk.dev/top-pypi-packages/top-pypi-packages-30-days.min.json`, `.../top-pypi-packages.json`, `.../top-pypi-packages.csv`

## Fixture (`fixtures/popularity/`)

| File | Content | Trimmed? |
|---|---|---|
| `top_pypi_head.json` | `top-pypi-packages.min.json` with all top-level keys and the first 50 of 15,000 `rows` | Yes; `_slopguard_note` key added |

## Observations

### URLs / redirects
- `https://hugovk.github.io/top-pypi-packages/` -> `301 Moved Permanently`, `Location: https://hugovk.dev/top-pypi-packages/` (GitHub Pages custom domain). Old file URLs also redirect: `https://hugovk.github.io/top-pypi-packages/top-pypi-packages-30-days.min.json` -> `301` -> `https://hugovk.dev/top-pypi-packages/top-pypi-packages-30-days.min.json`.
- The landing page currently advertises:
  - `https://hugovk.dev/top-pypi-packages/top-pypi-packages.min.json` (minified JSON)
  - `https://hugovk.dev/top-pypi-packages/top-pypi-packages.csv`
  - `https://hugovk.dev/top-pypi-packages/top-pypi-packages.json` (unminified)
- The legacy name `top-pypi-packages-30-days.min.json` still returns `200` with the SAME ETag (`"6b0e7045-c04b6"`) as `top-pypi-packages.min.json`. It is an alias, but the new name is the documented one.
- Page title: "A monthly dump of the 15,000 most-downloaded packages from PyPI." History notes: "2025-01: Fetch data for 15,000 PyPI packages", "2025-06: Fetch data for full month".

### HTTP
- `top-pypi-packages.min.json`: `200`, `Content-Type: application/json; charset=utf-8`, `Content-Encoding: gzip` (174,246 bytes on the wire; 787,638 bytes decompressed), `Last-Modified: Tue, 01 Dec 2026 06:59:17 GMT`, `ETag: W/"6b0e7045-c04b6"` (weak when gzip; strong `"6b0e7045-c04b6"` without), `Cache-Control: max-age=600`.
- `.json` (unminified): 877,674 bytes. `.csv`: 352,372 bytes, `text/csv`.
- Conditional requests work: `If-None-Match: W/"6b0e7045-c04b6"` + `Accept-Encoding: gzip` -> `304`; `If-Modified-Since: Tue, 01 Dec 2026 06:59:17 GMT` -> `304`.

### Format (`top-pypi-packages.min.json`)
- Top-level keys: `last_update`, `source`, `meta`, `rows`, `total_rows`, `rows_before_limit_at_least`, `statistics`.
  - `last_update`: `"2026-12-01 06:58:41"` (string, space-separated, no timezone).
  - `source`: `"ClickHouse"`. The data source string is ClickHouse, not BigQuery, although the page still thanks Google BigQuery and pypinfo. Do not hard-code assumptions about the source.
  - `meta`: `[{"name":"download_count","type":"Int64"},{"name":"project","type":"String"}]`.
  - `total_rows`: `15000`. `rows_before_limit_at_least`: `1072091`.
  - `statistics`: `{"elapsed", "rows_read", "bytes_read"}`.
- `rows`: **15,000** objects, each with exactly two fields: `download_count` (integer) and `project` (string). Sorted by `download_count` descending. First rows: `boto3` 2,441,414,355; `packaging`; `typing-extensions`. Last: `multiline-log-formatter` 66,556.
- All 15,000 `project` values are already in PEP 503 normalised form (0 differ from `re.sub(r"[-_.]+","-",n).lower()`), e.g. `typing-extensions`.
- JSON path for code: `$.rows[*].project`, `$.rows[*].download_count`, `$.last_update`.

## Verdicts

| # | Claim | Verdict |
|---|---|---|
| T1 | `hugovk.github.io/top-pypi-packages/` is the current home | UNVERIFIED (moved: 301 to `https://hugovk.dev/top-pypi-packages/`) |
| T2 | Current dataset URL is `https://hugovk.dev/top-pypi-packages/top-pypi-packages.min.json` | VERIFIED |
| T3 | Legacy `top-pypi-packages-30-days.min.json` still served (alias) | VERIFIED |
| T4 | Top-level keys `last_update, source, meta, rows, total_rows, rows_before_limit_at_least, statistics` | VERIFIED |
| T5 | Row fields `download_count` (int) and `project` (str) | VERIFIED |
| T6 | Row count 15,000, updated monthly | VERIFIED (count observed; "monthly" from page text; `Last-Modified` 2026-12-01) |
| T7 | Project names are PEP 503 normalised | VERIFIED (all 15,000) |
| T8 | Served gzip with ETag / Last-Modified | VERIFIED |
| T9 | Conditional requests (`If-None-Match`, `If-Modified-Since`) return 304 | VERIFIED |
| T10 | Data source is BigQuery | UNVERIFIED (JSON says `"source": "ClickHouse"`) |
