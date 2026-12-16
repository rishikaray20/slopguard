# Verification: GitHub Actions pins, permissions, composite actions, pre-commit hook schema, SARIF 2.1.0

- Verified on: 2026-12-17 (local date; fetched 2026-12-16 ~18:20-19:00 UTC)
- Method: `git ls-remote --tags https://github.com/<owner>/<repo>`, with annotated tags dereferenced via the `^{}` peeled entry. The latest tag was cross-checked against `GET https://api.github.com/repos/<repo>/releases/latest`.
- Fixtures: `docs/verification/fixtures/github-actions/` (`ls-remote_*.txt` raw output, `resolved_tags.json`, `releases_latest.txt`, `ghdocs/*.md`, `precommit/creating-new-hooks.txt`, SARIF schemas)

## 1. Action pins (latest release, full commit SHA)

"Commit SHA" is the commit the tag points to. For annotated tags it is the peeled `^{}` value; that is the value to put in `uses: owner/repo@<sha> # vX.Y.Z`.

| Action | Latest release tag | Released (GitHub API) | Commit SHA to pin (40 chars) | Tag type | Floating major tag -> same commit? | Verdict |
|---|---|---|---|---|---|---|
| actions/checkout | v7.0.1 | 2026-07-20 | `3d3c42e5aac5ba805825da76410c181273ba90b1` | lightweight | v7 -> same | VERIFIED |
| astral-sh/setup-uv | v10.4.2 | 2026-12-03 | `36300bab3f61b84e19f32b6bd26b7897f3c7e951` | lightweight | no `v10` major tag published | VERIFIED |
| actions/setup-node | v7.2.0 | 2026-12-02 | `8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce` | lightweight | v7 -> same | VERIFIED |
| actions/upload-artifact | v7.0.2 | 2026-10-07 | `cf430e030ddbb5b0abf93d22962f4752f3646cd9` | lightweight | v7 -> same | VERIFIED |
| actions/download-artifact | v8.0.2 | 2026-10-07 | `9000827ccba6bdab643e8b6fd33ac0654aef8333` | lightweight | v8 -> same | VERIFIED |
| github/codeql-action (use `github/codeql-action/upload-sarif@<sha>`) | v4.39.7 | (releases/latest returns the `codeql-bundle-v2.27.7` bundle release of 2026-12-14; v4.39.7 is the highest semver action tag) | `536ab0cf61cdc964bbc218ac93b5274e7c297b2c` (tag object `faf3e3d1797bc5b1e86869552ce4a683cbc8d678`) | annotated | v4 -> same commit | VERIFIED |
| actions/attest-build-provenance | v4.2.2 | 2026-08-06 | `4d101475d8b20a2381f78447822ac1eab6504dd8` | lightweight | v4 -> same | VERIFIED |
| pypa/gh-action-pypi-publish | v1.14.3 | 2026-10-20 | `7245906fb61fa33a13554f9d5fb856fe61758086` (tag object `aef6c9b6e301dc803e1bc9133e9ce67ae9b0906b`) | annotated | no `v1` tag. Branch `release/v1` (and `release/v1.14`) -> same commit `7245906f...` (checked with `git ls-remote --heads`) | VERIFIED |
| gitleaks/gitleaks-action | v3.0.0 | 2026-05-30 | `e0c47f4f8be36e29cdc102c57e68cb5cbf0e8d1e` | lightweight | v3 -> same | VERIFIED |
| hadolint/hadolint-action | v3.5.0 | 2026-08-24 | `06be81baf89a55ffd0e24b8f04a4185738dd3387` | lightweight | none | VERIFIED |
| anchore/sbom-action | v0.24.4 | 2026-11-23 | `dfcb83b97731532d72be422cbc51ee64adb6fd56` (tag object `cbc38865ddc58538a945a03d89c790e960422bf2`) | annotated | `v0` points to a **different** commit (`e22c389904149dbc22b58101806040fa8d37a610`), so do not use `@v0` | VERIFIED |
| CycloneDX/gh-python-generate-sbom (alternative) | v2.0.0 | **2023-09-14** (stale) | `39fe80937489538e12de5a7b427e078649ec44bb` | lightweight | v2 -> same | VERIFIED (not recommended: unmaintained since 2023. Prefer running `cyclonedx-py` from the `cyclonedx-bom` PyPI package, see tool-versions.md) |
| zizmorcore/zizmor-action (extra) | v0.9.2 | 2026-11-24 | `1b4550e929643b8b26a62303c6bd64814271a4f1` | lightweight | none | VERIFIED |

The tag-resolution script ignored pre-release and non-semver tags (e.g. `codeql-bundle-*`). See `resolved_tags.json` for the tag objects and peeled commits.

Caveats found:
- **gitleaks-action v3** README (at the pinned SHA): "`GITLEAKS_LICENSE` ... Only required for Organizations, not personal accounts." Getting the free key means submitting name, email and company through a Google form. If the repo is or will be org-owned, prefer running the gitleaks binary directly (v8.30.1, see container-image.md) rather than the action.
- **hadolint-action v3.5.0** is a `using: docker` action. Its Dockerfile pins `ghcr.io/hadolint/hadolint:v2.15.1-debian@sha256:9a3944b7fddcb947d1ffd90829ac1a6e5c30479223358f249d8b96c7d0019e27`, so it runs hadolint **2.15.1**, not the latest 2.16.1. It supports `format: sarif`.
- **attest-build-provenance**: artifact attestations work for public repos on all current plans; on Free/Pro/Team plans, private repos are not supported (README note).

## 2. Least-privilege `permissions:` guidance

Source: GitHub Docs, "Use GITHUB_TOKEN for authentication in workflows" (requested path `/en/actions/writing-workflows/choosing-what-your-workflow-does/controlling-permissions-for-github_token`, served via `https://docs.github.com/api/article/body?pathname=...`; saved as `ghdocs/controlling-permissions-for-github_token.md`):
> "As a good security practice, you should grant the `GITHUB_TOKEN` the least required access." ... "Use the `permissions` key in your workflow file to modify permissions for the `GITHUB_TOKEN` for an entire workflow or for individual jobs."

Source: "Secure use reference" (`ghdocs/security-hardening-for-github-actions.md`): "Principle of least privilege ... ensure that the credentials being used within workflows have the least privileges required." It also says to "Pin actions to a full-length commit SHA". **New in 2026:** the same page now says the best measure is a **workflow dependency lockfile** (`.github/workflows/actions.lock`, generated by the `gh actions-lock` CLI extension), which "supersedes SHA pinning for repositories that adopt it" (`ghdocs/workflow-dependency-lockfiles.md`). Verdict: VERIFIED. Recommended pattern: top-level `permissions: {}` or `contents: read`, and grant extra scopes per job.

## 3. Composite actions

Source: "Creating a composite action" (`ghdocs/creating-a-composite-action.md`) and "Metadata syntax reference" (`ghdocs/metadata-syntax-for-github-actions.md`). The `action.yml` example uses `runs:` / `using: "composite"` / `steps:`. VERIFIED.

## 4. SARIF upload needs `security-events: write`

Source: "Uploading a SARIF file to GitHub" (`ghdocs/uploading-a-sarif-file-to-github.md`). The example job has:
```yaml
permissions:
  # required for this workflow
  security-events: write
  # only required for workflows in private repositories
  actions: read
  contents: read
```
and `uses: github/codeql-action/upload-sarif@v4`. VERIFIED. GitHub limits (from `sarif-support-for-code-scanning.md`): at most 10 MB gzip-compressed per upload; 25,000 results per run, of which only the top 5,000 are shown; 25,000 rules per run.

## 5. pre-commit `.pre-commit-hooks.yaml` schema

Source: https://pre-commit.com/#creating-new-hooks (extracted text in `precommit/creating-new-hooks.txt`). VERIFIED.

| Key | Required? | Default | Meaning |
|---|---|---|---|
| `id` | required | - | hook id used in `.pre-commit-config.yaml` |
| `name` | required | - | shown during execution |
| `entry` | required | - | executable to run; may include fixed args (e.g. `autopep8 -i`) |
| `language` | required | - | how to install the hook (e.g. `python`) |
| `files` | optional | `''` | regex of files to run on |
| `exclude` | optional | `^$` | regex excluded from `files` matches |
| `types` | optional | `[file]` | file types (AND) |
| `types_or` | optional | `[]` | file types (OR) |
| `exclude_types` | optional | `[]` | types to exclude |
| `always_run` | optional | `false` | run even with no matching files |
| `fail_fast` | optional | `false` | stop running hooks if this one fails |
| `verbose` | optional | `false` | print output even on pass |
| `pass_filenames` | optional | `true` | if `false`, no filenames are passed |
| `require_serial` | optional | `false` | run in a single process |
| `description` | optional | `''` | metadata only |
| `language_version` | optional | `default` | |
| `minimum_pre_commit_version` | optional | `'0'` | |
| `args` | optional | `[]` | extra args |
| `stages` | optional | all stages | which git hook stages |

Other documented facts: the hook "must exit nonzero on failure or modify files". pre-commit sets `PRE_COMMIT=1` during execution (since 2.5.0). Documented example:
```yaml
- id: trailing-whitespace
  name: Trim Trailing Whitespace
  description: This hook trims trailing whitespace.
  entry: trailing-whitespace-fixer
  language: python
  types: [text]
```
Latest pre-commit on PyPI is 4.7.0 (see tool-versions.md).

## 6. SARIF 2.1.0 schema

| Schema | URL | sha256 of downloaded bytes | Draft | `$id` |
|---|---|---|---|---|
| SchemaStore (the URL GitHub's docs put in `$schema`) | https://json.schemastore.org/sarif-2.1.0.json (301 redirect to https://www.schemastore.org/sarif-2.1.0.json) | `c96eb2d311c37b0a38cbd18c52d79a68f778bbd2d831abed7412d9850740f785` | draft-07 | `https://raw.githubusercontent.com/oasis-tcs/sarif-spec/master/Schemata/sarif-schema-2.1.0.json` |
| OASIS errata01 (normative) | https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json | `c3b4bb2d6093897483348925aaa73af03b3e3f4bd4ca38cef26dcb4212a2682e` | draft-04 | same as URL |

Saved as `fixtures/github-actions/sarif-schema-2.1.0.json` (SchemaStore) and `fixtures/github-actions/sarif-schema-2.1.0.oasis.json` (OASIS). The two files differ: draft-07 vs draft-04, and `version` is `const: "2.1.0"` vs `enum: ["2.1.0"]`. Required sets are identical. **For golden tests use the SchemaStore (draft-07) file with a draft-07 validator, or pin by the sha256 above.**

Required fields:

| Path | JSON-Schema required? | GitHub code scanning required? |
|---|---|---|
| `version` (= "2.1.0") | yes | yes |
| `$schema` | no | yes (GitHub table) |
| `runs[]` | yes | yes |
| `runs[].tool.driver` | yes (`run.required=[tool]`, `tool.required=[driver]`) | yes |
| `runs[].tool.driver.name` | yes (`toolComponent.required=[name]`) | yes |
| `runs[].tool.driver.rules[].id` | yes, if rules are present (`reportingDescriptor.required=[id]`) | `rules[]` is required by GitHub, plus `shortDescription.text`, `fullDescription.text`, `help.text` |
| `runs[].results[]` | no | yes |
| `results[].message` (`text` or `id`) | **yes, the only required result property** | `message.text` required |
| `results[].ruleId` | **no** | **"Optional" in GitHub's table**, but used to filter alerts and "has to be the same across analysis". In practice always emit it |
| `results[].locations[]` | no | yes ("At least one location is required for code scanning to display a result"; max 10) |
| `locations[].physicalLocation.artifactLocation.uri` | no | yes |
| `region.startLine` (and per table `startColumn`, `endLine`, `endColumn`) | no | yes |
| `results[].partialFingerprints` | no | listed as required (GitHub computes it if missing when uploading via the action) |
| `results[].level` | no; enum `none/note/warning/error` | optional |

Verdict on the claimed "minimal required fields (version, runs[].tool.driver.name, results[].ruleId/message/locations)": **partially verified.** `version`, `runs`, `tool.driver.name` and `message` are schema-required. `ruleId` and `locations` are NOT schema-required. `locations` is required by GitHub to display a result. `ruleId` is optional even for GitHub but should be emitted. GitHub's "minimum required properties" example is in `ghdocs/sarif-support-for-code-scanning.clean.md`.

## 7. setup-uv inputs (caching) at the pinned commit

Source: https://raw.githubusercontent.com/astral-sh/setup-uv/36300bab3f61b84e19f32b6bd26b7897f3c7e951/action.yml, fetched 2026-12-17 (fixture `setup-uv-action-36300bab.yml`). VERIFIED.

- `enable-cache` defaults to `"auto"`: "enables caching on GitHub-hosted runners except for release, tag push, pull_request_target, and workflow_run events".
- `cache-dependency-glob` patterns are relative to the working directory. Other inputs used: `cache-suffix`, `python-version`.
- The slopguard composite action keeps `enable-cache: auto` and sets `cache-suffix: slopguard`. The cache only holds uv's wheel cache for the action's own locked dependencies, and the `auto` rule already turns it off for release-like events, where cache poisoning matters.

## 8. Workflow and action schemas (validation in tests)

Fetched 2026-12-16 21:22 UTC from SchemaStore. `json.schemastore.org` now redirects to `www.schemastore.org`. Both files are draft-07 and their `$id` values still name `json.schemastore.org`.

| File | URL | sha256 |
|---|---|---|
| `fixtures/github-actions/github-workflow.schema.json` | https://www.schemastore.org/github-workflow.json | `dc7058e3ec7d8bd25530d63120544f2b0b8331c0ca34db0ec0850fe8e8aa5560` |
| `fixtures/github-actions/github-action.schema.json` | https://www.schemastore.org/github-action.json | `e090fca7c184d19acf5823b5e58a9a6c06f8eab447f8c754781dd00b0c8c6b6d` |

`packages/slopguard/tests/unit/test_workflows.py` validates every workflow, the example workflow and `action.yml` against these schemas. It also checks that every `uses:` is pinned by a 40-character SHA, that no workflow uses `pull_request_target`, that workflow-level permissions are at most `contents: read`, and that the release jobs carry exactly the scopes in release.md. VERIFIED (the tests pass).

## 9. gitleaks binary checksum (pinned in ci.yml)

- Source: https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_checksums.txt, downloaded 2026-12-16 22:14 UTC (2026-12-17 local) with `curl -sSfL --proto '=https' --proto-redir '=https'`. The redirect went to `release-assets.githubusercontent.com` over https (HTTP 200). The tarball itself was not downloaded.
- Fixture: `fixtures/github-actions/gitleaks_8.30.1_checksums.txt` (sha256 of the file: `061476c21adaf5441516f96f185c1a4706a83cd6329b9b38762271b3d4a52fae`).
- Line used: `551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb  gitleaks_8.30.1_linux_x64.tar.gz`
- Pinned value: `GITLEAKS_SHA256: "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"` in the `gitleaks` job of `.github/workflows/ci.yml`. <!-- pragma: allowlist secret -->
- Decision: the job checks the tarball with `printf '%s  %s\n' "$GITLEAKS_SHA256" "$tarball" | sha256sum -c --strict -`. It no longer reads the checksums file at run time, because a checksums file from the same release only proves that two downloads agree; it cannot detect a replaced release asset. The value is trust-on-first-use from the date above. Signature verification (cosign) of the release was not done. Bumping `GITLEAKS_VERSION` requires recording a new checksum here.

## 10. Release workflow: unprivileged `verify` job

`release.yml` runs on any pushed `v*` tag, and `ci.yml` runs only on pushes to main and on PRs, so a tag on a commit that never went through CI could otherwise be built. Decision:

- A `verify` job with `permissions: contents: read` only (no `id-token`, no `attestations`) checks out with `fetch-depth: 0` and `persist-credentials: false`, and fails unless the tagged commit (`HEAD^{commit}`) is an ancestor of `refs/remotes/origin/main` (`git merge-base --is-ancestor`). The tag name reaches the script only through an `env:` variable.
- The same job runs the gates that need no secrets and were missing from the release: `duplication` (setup-node, `npm ci --ignore-scripts` from `tools/jscpd/package-lock.json`) and `workflows` (zizmor). Actions reuse the SHAs pinned in section 1; uv is 0.13.16. Caches are off (`enable-cache: false`, `package-manager-cache: false`); zizmor's cache-poisoning audit flags setup-node in a tag-triggered workflow without the latter.
- `build` has `needs: verify`, so no job with OIDC scopes starts before the npm- and zizmor-based gates pass. `build` keeps exactly `contents: read`, `id-token: write`, `attestations: write`.
- Not done (still owner checks, D16): requiring a successful `ci.yml` run on the tagged SHA, and gitleaks/hadolint in the release workflow. The ancestry check means the commit was merged to main, where `ci.yml` runs on push.
