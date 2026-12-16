# Verification: python:3.12-slim image digests, hadolint and gitleaks versions

- Verified on: 2026-12-17 (local date; fetched 2026-12-16 ~18:40 UTC)
- Fixtures: `docs/verification/fixtures/container-image/`

## Method

1. Anonymous pull token: `GET https://auth.docker.io/token?service=registry.docker.io&scope=repository:library/python:pull` (token not stored).
2. `GET https://registry-1.docker.io/v2/library/python/manifests/<tag>` with `Accept: application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json`. I recorded the `Docker-Content-Digest` header and also computed sha256 of the body; they match in every case.
3. Fetched the linux/amd64 child manifest by digest, then its config blob (for `created` and `PYTHON_VERSION`).

Saved: `headers_<tag>.txt` (response headers), `index_<tag>.json` (exact index bytes), `manifest_<tag>_linux-amd64.json`.

## Results

| Tag | Index digest (multi-arch, `application/vnd.oci.image.index.v1+json`) | linux/amd64 manifest digest | linux/arm64/v8 manifest digest | Image created | Python | Verdict |
|---|---|---|---|---|---|---|
| `python:3.12-slim` | `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` | `sha256:4a68d3169325c47e1bafbb86425220f03fbdff6f079a419e8d39407183288217` | `sha256:d85015f061f0c189e6cc615135bf107d344b9eedcfaaf9d13c45aca0377c6a35` | 2026-11-24T05:02:20Z | 3.12.16 | VERIFIED |
| `python:3.12-slim-trixie` | `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` (**identical to `3.12-slim`**, so `3.12-slim` is Debian trixie) | same as above | same as above | same | 3.12.16 | VERIFIED |
| `python:3.12-slim-bookworm` | `sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64` | `sha256:1475c4f5b6bcb7d35e57661d6f5d7429ec4041275633c15f2b49350ac898276d` | `sha256:209c477b2d5268b578d813ae5a4668682b55252a5b32ad1148dd49e937119101` | 2026-11-24T05:03:04Z | 3.12.16 | VERIFIED |

Recommended pin for the Dockerfile, as a multi-arch index digest so Docker resolves the platform:
```
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
```
or, amd64-only (single-platform manifest):
```
FROM python:3.12-slim-trixie@sha256:4a68d3169325c47e1bafbb86425220f03fbdff6f079a419e8d39407183288217
```
The image config env includes `PYTHON_VERSION=3.12.16`, `PYTHON_SHA256=b5796915dc45ff745cfb4e990a7e7c93d6f546328a102ce31448d69ebc37575c`.

Notes:
- The index also contains attestation manifests (`platform: unknown/unknown`, annotation `vnd.docker.reference.type: attestation-manifest`). Skip them when picking a platform.
- `library/python` tags are rebuilt regularly, so this digest will go stale. Re-run the method above (or use Dependabot/Renovate digest updates) to refresh it.

## hadolint and gitleaks latest versions

| Tool | Latest release | Published | Tag commit | Source | Verdict |
|---|---|---|---|---|---|
| hadolint | **v2.16.1** | 2026-12-07T12:58:46Z | `362774a60f0f9bec4aabb7c6c367a7c40630ee00` | https://api.github.com/repos/hadolint/hadolint/releases/latest + `git ls-remote --tags` | VERIFIED |
| gitleaks | **v8.30.1** | 2026-03-21T02:17:58Z | `83d9cd684c87d95d656c1458ef04895a7f1cbd8e` | https://api.github.com/repos/gitleaks/gitleaks/releases/latest + `git ls-remote --tags` | VERIFIED |

Raw output: `fixtures/github-actions/ls-remote_hadolint_hadolint.txt`, `ls-remote_gitleaks_gitleaks.txt`, `releases_latest.txt`.

Caveat: `hadolint/hadolint-action@v3.5.0` bundles hadolint **v2.15.1** (`ghcr.io/hadolint/hadolint:v2.15.1-debian@sha256:9a3944b7fddcb947d1ffd90829ac1a6e5c30479223358f249d8b96c7d0019e27`), not 2.16.1. See github-actions.md.
