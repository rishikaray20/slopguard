# Verification: release workflow, trusted publishing, SBOM, attestations, Marketplace

- Verified on: 2026-12-17. Quotes: `fixtures/release/quotes.md`. Action pins: `github-actions.md` section 1.

| Fact | Source | Observation | Verdict |
|---|---|---|---|
| R1 PyPI trusted publishing needs `id-token: write`, preferably at job level, and a GitHub environment is strongly encouraged | docs.pypi.org/trusted-publishers/using-a-publisher/ | quoted | VERIFIED |
| R2 pypa/gh-action-pypi-publish runs on Linux only, uploads `dist/` by default, and creates PEP 740 attestations by default (`attestations: 'true'`) with trusted publishing | README and action.yml at `7245906f` (v1.14.3) | quoted | VERIFIED |
| R3 attest-build-provenance v4 wraps actions/attest; `subject-path` accepts globs; permissions are `id-token: write` and `attestations: write`. `artifact-metadata: write` is only for storage records, which are only made with `push-to-registry: true`, so it is omitted (least privilege) | README/action.yml at `4d101475`; actions/attest README at `508db95d` | quoted | VERIFIED (omitting `artifact-metadata` follows from the docs but has not been exercised: DEFERRED D16) |
| R4 Artifact attestations work for public repos on all plans; private repos need Enterprise Cloud | actions/attest README | quoted | VERIFIED |
| R5 `cyclonedx-py requirements FILE --of JSON -o OUT` builds a CycloneDX SBOM from a requirements file (no uv subcommand exists) | cyclonedx-bom-tool usage page; version 9.0.2 in tool-versions.md | quoted | VERIFIED |
| R6 Marketplace: public repo, single `action.yml` at the root, unique `name`, 2FA; `branding.icon: shield` and `branding.color: orange` are valid | GitHub docs (metadata syntax; publish in Marketplace) | quoted | VERIFIED |
| R7 The name `slopguard` is free on Marketplace | Marketplace search (anonymous), GitHub users API, GitHub docs (re-checked 2026-12-17, see below) | No action is named exactly `slopguard`, but **a GitHub organization `slopguard` exists**, and the docs forbid an action name that matches a user or organization unless that owner publishes it | UNVERIFIED (D16): blocked unless the publisher controls the `slopguard` org |
| R8 Marketplace guidance that the repository "only includes the metadata file, code, and files necessary for the action" | GitHub docs (re-checked 2026-12-17, see below) | This monorepo also holds the research harness, so a listing may need a dedicated action repository. The enforced list does not mention workflow files | UNVERIFIED in practice (D16) |

## Re-check 2026-12-17: R7 (Marketplace name) and R8 (repository contents)

Sources (fetched 2026-12-17 with `curl -sS --max-time 20 -A "slopguard-verification/0.1"`, not signed in):
- https://github.com/marketplace?type=actions&query=slopguard and https://github.com/marketplace/actions/slopguard
- https://api.github.com/users/slopguard (only `login`, `type` and `created_at` recorded)
- https://docs.github.com/en/actions/how-tos/create-and-publish-actions/publish-in-github-marketplace ("Publishing actions in GitHub Marketplace")

Observations:
- The anonymous Marketplace search for `slopguard` returned `200` and "3 results". All three are actions by other publishers: **"SlopGuard dependency admission"** (`/marketplace/actions/slopguard-dependency-admission`), **"slopguard package check"** (`/marketplace/actions/slopguard-package-check`) and **"SlopGuard PyPI Dependency Check"** (`/marketplace/actions/slopguard-pypi-dependency-check`). `/marketplace/actions/slopguard` returned **404**, so no listing uses the bare name. The search did not need a sign-in.
- `GET /users/slopguard` returned **200**: `{"login": "slopguard", "type": "Organization", "created_at": "2026-02-25T22:09:00Z"}`.
- The docs list these requirements, which are enforced without review: "The action must be in a public repository." "Each repository must contain a single action metadata file (`action.yml` or `action.yaml`) at the root." "Repositories may include other actions metadata files in sub-folders, but they will not be automatically listed in the marketplace." "The name in the action's metadata file must be unique." "The name cannot match an existing action name published on GitHub Marketplace." **"The name cannot match a user or organization on GitHub, unless the user or organization owner is publishing the action."** "The name cannot match an existing GitHub Marketplace category." "GitHub reserves the names of GitHub features."
- The sentence "you'll need to ensure that the repository only includes the metadata file, code, and files necessary for the action" is in the prose before that list, not in the list itself. The article says nothing about `.github/workflows` files. "workflow" occurs once in the article, outside the Prerequisites section.
- This repository has one `action.yml`, at the root (`name: slopguard`), plus `.github/workflows/ci.yml` and `release.yml`.

Fixtures: `fixtures/release/marketplace_slopguard_2026-12-17.txt`, `fixtures/release/publish-in-github-marketplace_2026-12-17.txt`.

| ID | Claim | Verdict | Notes |
|---|---|---|---|
| R7 | The Marketplace action name `slopguard` is free | **UNVERIFIED** | Tested: no action is named `slopguard` (slug 404), but the org `slopguard` exists, so the docs rule out the name unless the publisher owns that org. Similar names are taken: "SlopGuard dependency admission", "slopguard package check", "SlopGuard PyPI Dependency Check". Docs do not say whether matching is case-insensitive. Final availability is only shown in the "Release Action" form at publish time. If the owner does not control the `slopguard` org, choose a distinct `name:` in `action.yml` |
| R8-a | Marketplace needs exactly one action metadata file at the repository root | **VERIFIED** | Docs (enforced list). This repo meets it: only `./action.yml` |
| R8-b | Marketplace refuses a repository that holds workflow files or other code besides the action | **UNVERIFIED** | Not stated as an enforced requirement. The docs advise that the repository "only includes the metadata file, code, and files necessary for the action", and nothing mentions workflow files. Whether a monorepo listing is accepted can only be seen in the "Release Action" form (D16) |


Verifier re-check (2026-12-17, independent pass): `/users/slopguard` again returned 200 (`Organization`, created 2026-02-25T22:09:00Z). `/marketplace/actions/slopguard` returned 404. The anonymous search again linked the same three listings. The docs page was re-fetched, and all quoted requirement sentences are present verbatim. In the article body (the `<article>` element only), "workflow" occurs once, in the note on renamed repositories ("workflows that use the affected action do not need to be updated"). `git ls-files` lists only the root `action.yml`. An untracked copy under `.claude/worktrees/` exists locally but is not part of the repository. R8-a stays VERIFIED. R7 and R8-b stay UNVERIFIED.
