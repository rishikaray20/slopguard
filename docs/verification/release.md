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
| R7 The name `slopguard` is free on Marketplace | not checked (needs a signed-in Marketplace search) | | UNVERIFIED (D16) |
| R8 Marketplace guidance that the repository "only includes the metadata file, code, and files necessary for the action" | GitHub docs | This monorepo also holds the research harness, so a listing may need a dedicated action repository | UNVERIFIED in practice (D16) |
