# Verbatim quotes recorded 2026-12-17 (pages fetched that day; no dates shown on the pages)

## https://docs.github.com/en/actions/reference/workflows-and-actions/metadata-syntax
- branding.icon: "The name of the v4.28.0 Feather icon to use." The supported-icon list contains `shield-off` and `shield`.
- branding.color: "The background color of the badge. Can be one of: `white`, `black`, `yellow`, `blue`, `green`, `orange`, `red`, `purple`, or `gray-dark`."

## https://docs.github.com/en/actions/how-tos/create-and-publish-actions/publish-in-github-marketplace
- "The action must be in a public repository."
- "Each repository must contain a single action metadata file (`action.yml` or `action.yaml`) at the root."
- "The `name` in the action's metadata file must be unique."
- "The `name` cannot match an existing action name published on GitHub Marketplace."
- "you'll need to ensure that the repository only includes the metadata file, code, and files necessary for the action."
- "Publishing requires you to use two-factor authentication."

## https://raw.githubusercontent.com/actions/attest-build-provenance/4d101475d8b20a2381f78447822ac1eab6504dd8/
- README: "As of version 4, `actions/attest-build-provenance` is simply a wrapper on top of [`actions/attest`]"
- action.yml inputs: subject-path, subject-digest, subject-name, subject-checksums, predicate-type, predicate, predicate-path, push-to-registry, create-storage-record, show-summary, github-token
- subject-path: "May contain a glob pattern or list of paths (total subject count cannot exceed 1024)."

## https://raw.githubusercontent.com/actions/attest/508db95dd578ae2727ebd6217d5ba78e4fbda05d/README.md (v4.2.1)
- "Ensure that the following permissions are set:" id-token: write, attestations: write, artifact-metadata: write
- "The `artifact-metadata` permission is necessary to create the artifact storage record."
- "if the `push-to-registry` option is set to true, the Action will also emit an [Artifact Metadata Storage Record]"
- Provenance example job permissions: id-token: write, contents: read, attestations: write
- "Artifact attestations are available in public repositories for all current GitHub plans."
- "To use artifact attestations in private or internal repositories, you must be on a GitHub Enterprise Cloud plan."

## https://docs.pypi.org/trusted-publishers/using-a-publisher/
- "IMPORTANT: this permission is mandatory for Trusted Publishing" (on `id-token: write`)
- "you **must** provide this permission at either the job level (**strongly recommended**) or workflow level (**discouraged**)"
- "Specifying a GitHub environment is optional, but strongly encouraged" (example: `environment: pypi`)

## https://raw.githubusercontent.com/pypa/gh-action-pypi-publish/7245906fb61fa33a13554f9d5fb856fe61758086/
- README: "it can only be used from within GNU/Linux based jobs in GitHub Actions CI/CD workflows"
- README: attestations for all distribution files are on by default with Trusted Publishing; "Support for generating and uploading digital attestations is currently limited to Trusted Publishing flows using PyPI or TestPyPI."
- action.yml: `attestations` default 'true' ("Enable support for PEP 740 attestations."); `packages-dir` default dist (commented; deprecated alias `packages_dir` default `dist`)

## https://cyclonedx-bom-tool.readthedocs.io/en/latest/usage.html
- Subcommands: environment (env, venv), requirements, pipenv, poetry. No uv subcommand.
- "-o <file>, --output-file <file>": "Path to the output file."; "--of <format>, --output-format <format>" choices JSON, XML (default JSON); "--sv <version>, --spec-version <version>" (default 1.6)
