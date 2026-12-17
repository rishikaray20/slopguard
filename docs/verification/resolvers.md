# Resolver-backed mode verification (pip, npm, uv)

Checked: 2026-12-17. The question was how to ask the real package manager what it would install without running package code. The local tools were pip 25.3 (Python 3.14), npm 11.9.0 (node 24.14.0) and uv 0.13.16 (`8787597ab 2026-12-15 x86_64-pc-windows-msvc`).

Every live probe ran in a new, empty temp directory outside the repository and used only `idna`, `requests`, `left-pad`, `is-number` or names starting with `zz-slopguard-probe-`. Nothing was installed. Git URLs in probes point at `example.invalid`, which never resolves. Where a probe project had to declare a build backend, it named a backend that does not exist (`requires = ["zz-slopguard-probe-404"]`), so any build attempt stops at "not found" and no code can run.

Docs were fetched with `curl -sS --max-time 20 -A "slopguard-verification/0.1"`. In the fixtures the user name is replaced by `<user>`. The pip docs site serves **v26.3.1**; the local pip is 25.3. pip source citations are to the **installed 25.3** files under `C:/Python314/Lib/site-packages/pip/_internal/`.

## Sources

- pip installation report: https://pip.pypa.io/en/stable/reference/installation-report/
- pip install CLI: https://pip.pypa.io/en/stable/cli/pip_install/ ; secure installs: https://pip.pypa.io/en/stable/topics/secure-installs/
- pip configuration: https://pip.pypa.io/en/stable/topics/configuration/ ; https://pip.pypa.io/en/stable/cli/pip_config/
- pip 25.3 installed source: `models/format_control.py`, `cli/cmdoptions.py`, `cli/parser.py`, `index/package_finder.py`, `resolution/resolvelib/factory.py`, `resolution/resolvelib/candidates.py`, `req/constructors.py`, `req/req_file.py`, `operations/prepare.py`, `distributions/__init__.py`, `distributions/sdist.py`, `build_env.py`, `commands/install.py`, `models/index.py`
- Warehouse (PyPI) source, `main`: `warehouse/forklift/metadata.py`, `warehouse/forklift/legacy.py` (raw.githubusercontent.com; commit list from api.github.com)
- npm 11.9.0 bundled docs: `docs/content/commands/npm-install.md`, `docs/content/using-npm/scripts.md`; bundled source: `@npmcli/config` (definitions.js, set-envs.js), `pacote` 21.1.0 (fetcher.js, git.js, file.js, dir.js), `@npmcli/arborist` (reify.js, build-ideal-tree.js)
- uv: `uv help`, `uv help pip install|pip compile|add|lock` (0.13.16); https://docs.astral.sh/uv/reference/cli/ , https://docs.astral.sh/uv/reference/settings/ , https://docs.astral.sh/uv/concepts/configuration-files/ , https://docs.astral.sh/uv/concepts/projects/dependencies/ (all HTTP 200)

## Fixtures (`fixtures/resolvers/`)

| File | Content | Trimmed? |
|---|---|---|
| `pip_report_idna.json` | `--dry-run --report -` JSON for `idna` + `_slopguard_note` (command, exit code, stderr) | `metadata.description` cut to 200 chars; `author_email` redacted |
| `pip_dryrun_vv_idna.txt` | `-vv` log with fresh cache: HTTP GETs, "Skipping link: No sources permitted", `.whl.metadata` download, cache contents | 71 per-file link lines removed; counts and first 10 skipped lines kept |
| `pip_notfound_report.txt` | not-found output with `--report -` (exit code, stdout size, stderr) | no |
| `pip_format_control_probe.txt` | `PIP_NO_BINARY` vs `--only-binary` probe; requirements-file override probe; verifier section: `--only-binary :all:` vs local dir / sdist URL / URL dependency in a find-links wheel, using a backend that does not exist | no |
| `pip_config_probe.txt` | `pip config list` / `debug` with and without env vars and `PIP_CONFIG_FILE` | no |
| `pip_source_excerpts.txt` | numbered excerpts from pip 25.3 source (cited below as file:line) | excerpts |
| `doc_pip_installation_report.txt`, `doc_pip_options_and_config.txt` | pip docs text excerpts | excerpts |
| `warehouse_direct_dependency_check.txt` | Warehouse forklift excerpts + commit ids/dates | excerpts |
| `npm_package_lock_only.txt` | `--package-lock-only` run: stdout, file list, package.json before/after, full lockfile, debug log | no |
| `npm_dry_run_json.txt` | `--dry-run --json` run: stdout verbatim, files | no |
| `npm_allow_git_none_probe.txt` | `EALLOWGIT` probes (CLI spec and package.json dep) | no |
| `npm_config_probe.txt` | `npm config get/ls [--json]` with project `.npmrc`, fake token, env override | key subset of the 169/170-key JSON |
| `npm_notfound_lock_only.txt` | E404 / ETARGET under `--package-lock-only`, plus `--json` | no |
| `npm_docs_and_source_excerpts.txt` | bundled docs + pacote/arborist/config source excerpts | excerpts |
| `uv_pip_install_dry_run.txt` | `uv pip install --dry-run --no-build` (found, not found, `-v` fresh cache) | no |
| `uv_pip_compile.txt` | `uv pip compile` output forms and not-found | no |
| `uv_project_add_lock.txt` | `uv add --no-sync --no-build`, `uv lock --dry-run` (diff, full uv.lock, failures) | no |
| `uv_no_build_path_sources.txt` | `--no-build` against local path sources and a dynamic-metadata root project | no |
| `uv_help_and_docs_excerpts.txt` | uv help text, docs excerpts, hidden `--show-settings` excerpt | excerpts |

## Observations

### A. pip 25.3

**A1. `pip install --dry-run --report - --quiet --ignore-installed --only-binary :all: idna`** (temp dir; I added `--cache-dir <probe>/cache` to see what gets written)
- exit `0`. stdout was the JSON only. stderr held only the self-version-check notice (`[notice] A new release of pip is available: 25.3 -> 26.3.1`), which pip prints even with `--quiet`.
- Top-level keys are `version` (the **string** `"1"`), `pip_version` (`"25.3"`), `install` and `environment`. The `environment` keys are the PEP 508 marker names: `implementation_name`, `implementation_version`, `os_name`, `platform_machine`, `platform_python_implementation`, `platform_release`, `platform_system`, `platform_version`, `python_full_version`, `python_version`, `sys_platform`.
- Per-item keys are `download_info`, `is_direct`, `is_yanked`, `metadata` and `requested`. For idna: `metadata.name` = `idna`, `metadata.version` = `3.22`, `download_info.url` = `https://files.pythonhosted.org/packages/30/a7/.../idna-3.22-py3-none-any.whl`, and `download_info.archive_info` = `{hash: "sha256=31a3...", hashes: {sha256: "31a3..."}}`. `is_direct` = false, `requested` = true, `is_yanked` = false. `metadata` keys: `author_email, classifier, description, description_content_type, license_expression, license_file, metadata_version, name, project_url, provides_extra, requires_dist, requires_python, summary, version`.
- The docs say `version` "will change only if ... backward incompatible changes are introduced ... Tools must check this field". They also say `requested_extras` is "only present when the requested field is true". It was absent for idna because no extras were requested. The docs call the format "not a PyPA interoperability standard" and say it is "not meant to be a lock file format". The docs' own example (`... "pydantic>=1.9" git+https://github.com/pypa/packaging@main`) includes a VCS URL, and resolving that builds code (see A2).
- **What was fetched** (`-vv`, fresh cache): `GET /simple/idna/` (200, 10849 bytes, `application/vnd.pypi.simple.v1+json`), then `Obtaining dependency information for idna from .../idna-3.22-py3-none-any.whl.metadata` → `GET ...whl.metadata` 200, 7159 bytes, `Downloading idna-3.22-py3-none-any.whl.metadata (7.2 kB)`. **Only the PEP 658 metadata file was fetched; the 70,668-byte wheel was not.** I did not test what happens when the index serves no `.metadata` file.
- **What was written**: under the cache dir, `http-v2/` entries for the two responses, plus `selfcheck/` when `--disable-pip-version-check` is absent. pip also created `%TEMP%\pip-build-tracker-*`, `pip-install-*`, `pip-ephem-wheel-cache-*`, `pip-unpack-*` and `pip-metadata-*` directories, and all of them were gone after exit. site-packages (system and user) was unchanged. Without `--cache-dir`, the cache is pip's default cache dir.
- With `--report -` and **without** `--quiet`, pip's log lines (`Collecting idna`, `Would install idna-3.22`, and the `-v` output) go to **stdout** and are mixed into the JSON. With `-v --quiet` the two cancel out. To get verbose logs, write the report to a file instead (`--report <file>`).

**A2. Does `--only-binary :all:` prevent building?**
- (a) **sdist-only index candidates: yes.** `FormatControl.get_allowed_formats` (`models/format_control.py:61-71`) removes `"source"` when `":all:"` is in `only_binary`. `PackageFinder.make_link_evaluator` (`index/package_finder.py:731-738`) passes that to `LinkEvaluator`, which rejects every non-wheel link with `No sources permitted for <name>` (`index/package_finder.py:221-224`). The live idna log shows 44 such lines (every `.tar.gz`, including the only files of idna 0.2 … 1.1) and 34 `Found link` lines (all `.whl`). Docs (pip_install): "Do not use source packages ... Packages without binary distributions will fail to install when this option is used on them." The probe with a fake name (`zz-slopguard-probe-404`) only produced not-found (A5), as expected.
- (b) **Local directory requirements: no.** Format control is consulted only inside `PackageFinder` (`get_allowed_formats` has one caller, `package_finder.py:733`). The other uses are `cli/req_command.py:361`, which passes the options into the finder, `req/req_file.py:433`, which lets requirement-file options change it (A4), and `build_env.py:182-189`, which forwards the flags to the build-dependency subprocess. A requirement that has a link (a local directory, archive path or URL) takes `factory.py:484-512` → `_make_base_candidate_from_link` → `LinkCandidate`/`EditableCandidate`, with no format check. Only `_fail_if_link_is_unsupported_wheel` (wheel tags) runs. `LinkCandidate._prepare_distribution` → `preparer.prepare_linked_requirement` (`candidates.py:327-329`). Editables use `prepare_editable_requirement` (`candidates.py:352-353`). Then `operations/prepare.py:610-611` (existing dir: no download) → `_get_prepared_distribution` (`prepare.py:65-80`) → `make_distribution_for_install_requirement` returns `SourceDistribution` for anything that is not a wheel (`distributions/__init__.py:7-21`) → `prepare_distribution_metadata` installs build deps and calls `self.req.prepare_metadata()` (`distributions/sdist.py:35-71`), which is the PEP 517 metadata hook, i.e. it runs the project's build backend. The docs say the same: "For local directories, or explicitly specified source distributions (sdists), pip determines project metadata using the project's build backend."
- (c) **Direct URL requirements: no**, by the same path. `unpack_url` (`prepare.py:152-192`) clones VCS links (`unpack_vcs_link`) or downloads and unpacks archives, and the result is then prepared as a `SourceDistribution` unless the link is a `.whl`. A direct URL to a wheel is not built.
- (d) **Direct URL dependencies declared in a wheel's metadata: not via `--only-binary`, but pip has a separate guard for PyPI.** Candidate dependencies go through `make_requirements_from_spec` → `install_req_from_req_string` (`candidates.py:263-269`, `cli/req_command.py:195`). That function raises `InstallationError("Packages installed from PyPI cannot depend on packages which are not also hosted on PyPI. ...")` when the requirement has a URL **and** the parent's link netloc is `files.pythonhosted.org` or `test-files.pythonhosted.org` (`req/constructors.py:454-469`, `models/index.py:25-28`). If the parent came from any other index, `--find-links` or a local file, the URL dependency follows the same link path as (c) and is built if it is not a wheel.
- **Verifier probe (added later on 2026-12-17)** for (b), (c) and (d): this used a probe project whose `[build-system]` names a backend that does not exist, and `--no-index`, so no third-party code could run. pip 25.3 with `--dry-run --only-binary :all:` still went on to "installing build dependencies" for (b) a local directory, (c) `name @ file:///...tar.gz`, and (d) a hand-made `--find-links` wheel whose `Requires-Dist` is a `file://` sdist URL. Each run exited `1`, with no report on stdout, because the backend could not be found (`pip_format_control_probe.txt`, verifier section). These probes did not cover VCS URLs or the `files.pythonhosted.org` guard.

**A3. PyPI and direct-URL `Requires-Dist`.** In Warehouse `main`, the upload form's `Requires-Dist` is rejected with `Can't have direct dependency: <req>` (`metadata.py:316-329`). `Provides-Dist` and `Obsoletes-Dist` are rejected too (`metadata.py:310-314`, `_direct_dependency_errors` at 116-142). Since commit `597ae0c7a125` (2026-10-01, "fix(forklift): reject direct dependencies in artifact metadata (#20643)"), the artifact's own wheel `METADATA` / sdist `PKG-INFO` is also checked (`validate_artifact_dependencies`, `metadata.py:145-170`; called from `legacy.py:1466-1471` for sdists and `legacy.py:1675-1680` for wheels, giving HTTP 400). That docstring says the form "can omit dependencies that the artifact still declares", which means the artifact itself was **not** checked before that commit. I could not observe whether production pypi.org runs this code, because doing so would mean uploading. Files uploaded before the fix may still declare URL dependencies, and metadata produced at build time from an sdist is never checked by PyPI.

**A4. `PIP_NO_BINARY=:all:` + CLI `--only-binary :all:`.** The live run exited `1` with the normal not-found errors (`--no-index`). Using pip's own parser in-process (no network): env alone gives `FormatControl({':all:'}, set())`, and env plus CLI gives `FormatControl(set(), {':all:'})`. **CLI wins.** The reason: `_update_defaults` applies config, then `:env:` values, by invoking the option callbacks (`cli/parser.py:207-208`, `255-263`). The CLI callback then runs `handle_mutual_excludes`, which for `:all:` clears **both** sets and sets the target to `{':all:'}` (`format_control.py:38-59`). Docs: "Command line options override environment variables, which override the values in a configuration file." The reverse (`PIP_ONLY_BINARY=:all:` + CLI `--no-binary :all:`) gives `FormatControl({':all:'}, set())`, so the last writer wins.
- **Requirements files override the CLI.** For each line, `req_file.py:425-444` sets `defaults.format_control = finder.format_control` (the same object). A line `--no-binary :all:` in a `-r` file therefore mutates the finder after the CLI was parsed. The in-process probe used a real `PackageFinder` built by `InstallCommand._build_package_finder` and `parse_requirements` as `get_requirements` calls it (`install.py:339-354`). Format control went from `FormatControl(set(), {':all:'})` (allowed `['binary']`) to `FormatControl({':all:'}, set())` (allowed `['source']`).

**A5. Not found with `--dry-run --report -`:** exit `1`, **stdout empty (no JSON at all)**, and stderr `ERROR: Could not find a version that satisfies the requirement zz-slopguard-probe-404 (from versions: none)` / `ERROR: No matching distribution found for zz-slopguard-probe-404`. Running `idna zz-slopguard-probe-404` together gives the same result: one bad name means no report for any name. `idna==0.0.1` lists `(from versions: 2.0, 2.1, ..., 3.22)`. Under `--only-binary :all:` the sdist-only versions 0.2 … 1.1 are missing from that list.

**A6. Effective pip config.**
- `pip config list` prints one `section.key='value'` line per value. It prints nothing (exit 0) when nothing is set. `PIP_*` environment variables appear as `:env:.<key>='...'`, e.g. `:env:.no-binary=':all:'`, `:env:.config-file='...'`.
- `pip config debug` prints the blocks `env_var:` (each `PIP_*` as `NAME='value'`), `env:` (the `PIP_CONFIG_FILE` file, `exists: True/False`, and its values), `global:`, `site:` and `user:`, one indented `<path>, exists: <bool>` line per file, and values under files that exist.
- With `PIP_CONFIG_FILE` set to an existing file, the `user:` block disappears. The docs say "if a file exists at the location that this is set to, the user config file will not be loaded."
- `pip --isolated config list` dropped the `:env:` entries but still listed the values from the `PIP_CONFIG_FILE` file. This was observed only; I did not look for its cause in the source.
- `pip config get global.index-url` with no value set gives exit `1` and `ERROR: No such key - global.index-url`.

### B. npm 11.9.0

**B1. `npm install --package-lock-only --ignore-scripts --no-audit --no-fund --allow-git=none left-pad`** (package.json `{"name":"probe","version":"1.0.0","dependencies":{"is-number":"^7.0.0"}}`)
- exit `0`. stdout was `up to date in 1s` (sic) and stderr was empty.
- Files afterwards: `package.json` was **rewritten** (`"left-pad":"^1.3.0"` added) and `package-lock.json` was created. **No `node_modules`.**
- Lockfile: `"lockfileVersion": 3`, `"requires": true`. `packages[""]` holds the root name, version and dependencies. `packages["node_modules/left-pad"]` = `{version: "1.3.0", resolved: "https://registry.npmjs.org/left-pad/-/left-pad-1.3.0.tgz", integrity: "sha512-XI5M...", deprecated: "use String.prototype.padStart()", license: "WTFPL"}`. `node_modules/is-number` is analogous and also has `engines`.
- Network (debug log): only `GET https://registry.npmjs.org/is-number` and `.../left-pad`, the **full** packuments (arborist passes `fullMetadata: true`, `build-ideal-tree.js:1200-1214`). No tarballs were fetched.
- Written outside the project: the npm cache `_cacache` (2 index entries and 1 content blob, the left-pad packument) and `_logs/*-debug-0.log`.
- Source: `reify.js:101` skips mkdir / `node_modules` validation when `packageLockOnly`, and `reify.js:266-270` returns before touching the filesystem (only a quick audit, which `--no-audit` disables).

**B2. `npm install --dry-run --json ... left-pad`** (fresh dir): exit `0`. stdout was **two human lines and then JSON**: `add left-pad 1.3.0`, `add is-number 7.0.0`, then `{"add":[{"name","version","path"}],"added":2,"audited":0,"change":[],"changed":0,"funding":0,"remove":[],"removed":0}`. The `path` values are absolute `...\node_modules\<name>` paths that were never created. There are **no `resolved`/`integrity` fields.** No files were written (package.json unchanged, no lockfile, no node_modules).

**B3. `--allow-git` and scripts.**
- The bundled `npm-install.md` says: "`allow-git` Default: "all" Type: "all", "none", or "root" ... Limits the ability for npm to fetch dependencies from git references ... `none` prevents any git dependencies from being fetched and installed. `root` only allows git dependencies defined in your project's package.json ...".
- Implementation: `pacote/lib/fetcher.js:472-497` throws `EALLOWGIT` in `FetcherBase.get` for every `git` spec before a `GitFetcher` exists.
- Probes: a CLI git spec and a git dependency in package.json each gave exit `1` with `npm error code EALLOWGIT` / `npm error Fetching packages from git has been disabled` / `npm error Refusing to fetch "<spec>"`. No lockfile was written, and the debug log shows no network or git activity.
- `ignore-scripts` docs: "If true, npm does not run scripts specified in package.json files." `scripts.md`: "If a package being installed through git contains a `prepare` script, its `dependencies` and `devDependencies` will be installed, and the prepare script will be run, before the package is packaged and installed."
- Source on git deps: for a hosted git spec with a resolved commit, `GitFetcher.manifest()` delegates to `FileFetcher.manifest`, which **extracts the tarball** (`git.js:297-303`, `file.js:19-27`). That reaches `GitFetcher[_tarballFromResolved]` → `#prepareDir` (`git.js:193-199`). If the repo's package.json has `prepare`, `install`, `preinstall`, `postinstall`, `build`, `prepack` or `workspaces`, this spawns `npm install --force ... --no-package-lock-only --no-dry-run` in the clone (`git.js:152-190`, `fetcher.js:96-121`). `#prepareDir` in `git.js` does not check `ignoreScripts` itself, while `dir.js:35` does. Whether the CLI's `--ignore-scripts` reaches that child npm through the `npm_config_*` environment export (`set-envs.js`) was **not** tested live. See RS24.

**B4. Config.**
- `npm config get registry` prints the bare value (`https://registry.npmjs.org/`).
- `npm config ls --json` prints one flat JSON object (169 keys in a plain dir, key → effective value, no origin information).
- With a project `.npmrc` containing `@zzprobe:registry=https://example.invalid/` (dir with package.json), the JSON gains `"@zzprobe:registry": "https://example.invalid/"` (170 keys), and `npm config get @zzprobe:registry` returns it. The text form `npm config ls` labels sources (`; "project" config from <dir>\.npmrc`, `; "env" config from environment`).
- `npm_config_registry=https://example.invalid/env/` is reflected in both `get` and `ls --json`.
- A fake `//example.invalid/:_authToken=...` line is **omitted** from `--json`, shown as `(protected)` in text, and `npm config get` on it fails with exit 1: "option is protected, and cannot be retrieved in this way".

**B5. Not found under `--package-lock-only`:** exit `1`, stdout empty, no lockfile, package.json unchanged. stderr was `npm error code E404` / `npm error 404 Not Found - GET https://registry.npmjs.org/zz-slopguard-probe-404 - Not found` / `npm error 404  The requested resource 'zz-slopguard-probe-404@*' could not be found or you do not have permission to access it.` and so on. A missing version gives `npm error code ETARGET` / `npm error notarget No matching version found for is-number@99.0.0.`. With `--json`, stdout additionally carries `{"error":{"code":"E404","summary":"Not Found - GET ...","detail":"The requested resource ..."}}`.

### C. uv 0.13.16

**C1. `uv pip install --dry-run --no-build idna`** in a temp venv (`uv venv .venv`, CPython 3.12.16): exit `0`. stdout was **empty**. Everything went to **stderr**: `Resolved 1 package in 149ms` / `Would install 1 package` / ` + idna==3.22` (with a fresh cache there is also `Would download 1 package`). In the `-v` run, uv fetched only `https://pypi.org/simple/idna/` and `.../idna-3.22-py3-none-any.whl.metadata`; the wheel itself was not downloaded. The venv's site-packages was unchanged; only `.venv/.lock` was touched. `zz-slopguard-probe-404` gave exit `1` and stderr `error: No solution found when resolving dependencies` / `  cause: Because zz-slopguard-probe-404 was not found in the package registry and you require zz-slopguard-probe-404, we can conclude that your requirements are unsatisfiable.`

**C2. `uv pip compile --no-build --no-header --no-annotate -`** with `idna` on stdin: exit `0`, stdout `idna==3.22`, stderr `Resolved 1 package in 3ms`. With `--emit-index-url`, stdout is `--index-url https://pypi.org/simple`, a blank line, then `idna==3.22`. With annotations on, transitive packages carry `    # via requests`. The output has no per-package URL or hash. Help lists `--generate-hashes` and `--format <requirements.txt|pylock.toml>`; neither was run. Not found gives exit `1` and the same error text as C1. No files were written.

**C3. `uv add --no-sync --no-build idna`** (minimal pyproject, no `[build-system]`): exit `0`, stderr `Using CPython 3.12.16` / `Resolved 2 packages in 13ms`.
- `pyproject.toml` was rewritten to `dependencies = [\n    "idna>=3.22",\n]` and `uv.lock` was created. **No `.venv` was created.**
- `uv.lock`: `version = 1`, `revision = 5`, `requires-python = ">=3.12"`. Each package is a `[[package]]` with `name`, `version` and `source = { registry = "https://pypi.org/simple" }`, plus `sdist = { url, hash, size, upload-time }` and `wheels = [{ url, hash, size, upload-time }]`. The root package has `source = { virtual = "." }` and `[package.metadata] requires-dist`.
- When resolution fails, `uv add` exits `1` (`error: Failed to add dependencies` ... plus a `--frozen` hint) and leaves pyproject.toml unchanged.
- `uv lock --dry-run` **exists** in 0.13.16 ("Perform a dry run, without writing the lockfile"). It printed `Add idna v3.22` / `Add probe v0.1.0` to stderr and wrote nothing.

**C4. Docs on `--no-build`.** `uv help pip install` / `pip compile` say: "When enabled, uv will reuse cached wheels from previously built source distributions, but operations that require building a source distribution will exit with an error. uv may still build editable requirements, and their build backends may run arbitrary Python code. Alias for `--only-binary :all:`." `uv help add` / `lock` and the CLI reference add: "First-party packages, such as projects in the workspace, will still be built. uv will also still build editable requirements ...". **The phrase "resolving will not run arbitrary Python code" does not appear** on the CLI reference page or in the help output.
- Config docs: "Settings provided via environment variables take precedence over persistent configuration, and settings provided via the command line take precedence over both." uv searches for `pyproject.toml` / `uv.toml` "in the current directory, or in the nearest parent directory", then user and system `uv.toml`, and `--no-config` disables discovery.
- `uv help` lists no config command, and `uv config` gives `error: unrecognized subcommand 'config'`. A **hidden** `--show-settings` flag (not in any help output or the fetched docs pages) printed 220 lines of Rust `Debug` structs. They showed the effective index (`given: Some("https://example.invalid/simple")` from `UV_INDEX_URL`, `origin: Some(Cli)`) and `build_options: BuildOptions { no_binary: None, no_build: All }`. It does not resolve.

**C5. `--no-build` and sources** (fake-backend probes, `uv_no_build_path_sources.txt`):
- Non-editable `[tool.uv.sources]` path dependency with dynamic metadata, `uv lock --dry-run --no-build`: exit 1, `Failed to build \`zz-slopguard-probe-dep @ file:///...\`` / `cause: Building source distributions for \`zz-slopguard-probe-dep\` is disabled`. Without `--no-build`, the same project tried to resolve `build-system.requires` (it would have built).
- `editable = true` path source with `uv lock --dry-run --no-build`, and `uv pip install --dry-run --no-build -e ../dep`: both were **refused** with the same "is disabled" message. So the "may still build editable requirements" warning did not fire in this case.
- **The root project itself** with dynamic metadata: `uv lock --dry-run --no-build` and `uv add --no-sync --no-build idna` **both tried to build it** (`Failed to resolve requirements from \`build-system.requires\``), as the docs say ("First-party packages ... will still be built").
- Git sources were not probed. The docs do not say explicitly whether a git source counts as "building a source distribution".

## Claims

| ID | Claim | Verdict | Notes |
|---|---|---|---|
| RS1 | `pip install --dry-run --report - --quiet --ignore-installed --only-binary :all: <name>` exits 0 and prints a JSON report with top-level `version` ("1", a string), `pip_version`, `install`, `environment`; items carry `metadata` (`name`, `version`, `requires_dist`, ...), `download_info.url` (+`archive_info.hashes`), `is_direct`, `is_yanked`, `requested` | **VERIFIED** | `pip_report_idna.json`; docs `doc_pip_installation_report.txt` |
| RS2 | The report format is stable at version "1" (since pip 23.0), and consumers must check `version`; `requested_extras` appears only when `requested` is true | **VERIFIED** | docs. `requested_extras` was not exercised live |
| RS3 | For a PyPI wheel with PEP 658 metadata, the dry run downloads only `<wheel>.metadata`, not the wheel | **VERIFIED** | `pip_dryrun_vv_idna.txt` (7159-byte GET; no wheel GET). Indexes without `.metadata` were not tested |
| RS4 | The dry run writes nothing outside pip's cache except temp dirs under `%TEMP%` that are deleted on exit; site-packages is untouched | **VERIFIED** | same fixture, which includes the verifier re-check (`find -newer` on both site-packages and on `%TEMP%\pip-*` found nothing). With `--disable-pip-version-check`, `selfcheck/` is not written |
| RS5 | stdout carries only JSON only with `--quiet`; without it, log lines (including `-v` output) go to stdout and mix with the JSON; the version-check notice goes to stderr even with `--quiet` | **VERIFIED** | verifier re-run in `pip_dryrun_vv_idna.txt` (without `--quiet`: `Collecting idna` and `Would install idna-3.22` on stdout around the JSON; notice on stderr with `--quiet`; 0 stderr bytes with `--disable-pip-version-check`); `--report` help text says to combine with `--quiet` |
| RS6 | `--only-binary :all:` excludes sdists from index candidates (`No sources permitted for <name>`), so sdist-only versions never reach the resolver | **VERIFIED** | live log (44 skipped sdists) + `package_finder.py:221-224`, `format_control.py:61-71` + docs |
| RS7 | `--only-binary :all:` does NOT stop pip from running the build backend for local directory requirements | **VERIFIED** | source: `factory.py:484-512`, `candidates.py:327-329`, `prepare.py:65-80,610-611`, `distributions/__init__.py:7-21`, `sdist.py:35-71`; docs "pip determines project metadata using the project's build backend". Verifier probe with a backend that does not exist: pip reached "installing build dependencies" (`pip_format_control_probe.txt`) |
| RS8 | Same for direct URL requirements (sdist archive URL, VCS URL); a direct `.whl` URL is not built | **VERIFIED** | source: `prepare.py:152-192` (+ RS7 path). Verifier probe for the archive case (`name @ file:///...tar.gz`) reached "installing build dependencies". VCS URLs: source only |
| RS9 | URL dependencies inside metadata bypass `--only-binary`; pip refuses them only when the parent was downloaded from `files.pythonhosted.org` / `test-files.pythonhosted.org` | **VERIFIED** | source: `constructors.py:454-469`, `models/index.py:25-28`, `candidates.py:263-269`. Verifier probe: a `--find-links` wheel with a `file://` sdist URL dependency led pip to build that dependency. The PyPI-netloc guard is source only |
| RS10 | Warehouse `main` (PyPI's upload code) rejects uploads whose `Requires-Dist` (and `Provides-/Obsoletes-Dist`) contains a direct URL reference, in the upload form and, since commit `597ae0c7a125` (2026-10-01), in the wheel METADATA / sdist PKG-INFO | **VERIFIED** | Warehouse `main` source (`warehouse_direct_dependency_check.txt`; re-fetched by the verifier, line numbers and commit date match). This verifies the source only: whether pypi.org runs this commit could not be observed |
| RS11 | No file on PyPI declares a direct-URL dependency in its metadata | **UNVERIFIED** | The artifact-level check only dates from commit 597ae0c7a125 (2026-10-01); older uploads and build-time sdist metadata are not covered. Keep RS9's guard and do not rely on PyPI alone |
| RS12 | A CLI `--only-binary :all:` overrides `PIP_NO_BINARY=:all:` | **VERIFIED** | `pip_format_control_probe.txt` (in-process parse) + `parser.py:207-208,255-263`, `format_control.py:38-59` + docs precedence |
| RS13 | A `--no-binary :all:` line inside a `-r` requirements file re-enables sdists despite CLI `--only-binary :all:` | **VERIFIED** | in-process probe with a real `PackageFinder`; `req_file.py:425-444`, `install.py:339-354` |
| RS14 | Unknown name with `--report -`: exit 1, no JSON on stdout, stderr `ERROR: Could not find a version that satisfies the requirement X (from versions: none)` + `ERROR: No matching distribution found for X`; one bad name suppresses the whole report | **VERIFIED** | `pip_notfound_report.txt` |
| RS15 | Under `--only-binary :all:`, versions that have only sdists are left out of the `from versions:` list | **VERIFIED** | `idna==0.0.1` lists 2.0 … 3.22 and omits 0.2 … 1.1 (sdist-only). The verifier checked PyPI's simple JSON: exactly 0.2 … 1.1 have no wheel, and the 34 versions that do are the 34 listed (`pip_notfound_report.txt`). A wholly sdist-only project would then read `(from versions: none)` like a missing one; this follows from the observation but was not probed |
| RS16 | `pip config list` prints `section.key='value'` lines, with env vars as `:env:.<key>`; `pip config debug` lists `env_var`/`env`/`global`/`site`/`user` with file paths, `exists:` flags and values | **VERIFIED** | `pip_config_probe.txt`; docs `pip config` subcommand list |
| RS17 | pip precedence: CLI > env vars > config files; `PIP_CONFIG_FILE` loads last and suppresses the user file when the target exists | **VERIFIED** | docs + `pip config debug` observation |
| RS18 | `npm install --package-lock-only --ignore-scripts --no-audit --no-fund --allow-git=none <name>` exits 0, writes only `package.json` (adds `<name>: ^x.y.z`) and `package-lock.json`, and does not create `node_modules` | **VERIFIED** | `npm_package_lock_only.txt`; `reify.js:101,266-270` |
| RS19 | The lockfile is v3 with a `packages` map keyed `""` and `node_modules/<name>`, each holding `version`, `resolved` (registry tarball URL) and `integrity` (sha512), plus `license`/`engines`/`deprecated` when present | **VERIFIED** | same fixture |
| RS20 | With `--package-lock-only`, npm fetches only full packuments (no tarballs) and writes its cache and debug log outside the project | **VERIFIED** | debug log in the fixture; `build-ideal-tree.js:1200-1214` (`fullMetadata: true`) |
| RS21 | `npm install --dry-run --json` writes no files, but its stdout is not pure JSON (`add <name> <ver>` lines come first) and has no `resolved`/`integrity` | **VERIFIED** | `npm_dry_run_json.txt` |
| RS22 | `--allow-git=none` refuses every git spec (CLI or package.json) with `EALLOWGIT` before any git/network activity | **VERIFIED** | bundled docs + `fetcher.js:472-497` + `npm_allow_git_none_probe.txt` |
| RS23 | Under `--package-lock-only`, registry packages' lifecycle scripts do not run (no reify of `node_modules`) | **VERIFIED** | `reify.js:266-270` + probe (no node_modules). Only registry packages were exercised |
| RS24 | A git dependency's `prepare`/install scripts never run under `--package-lock-only --ignore-scripts` (without `--allow-git=none`) | **UNVERIFIED** | not tested. pacote's `GitFetcher` can spawn `npm install --force --no-package-lock-only` in the clone during manifest resolution (`git.js:152-199,297-303`, `file.js:19-27`) without checking `ignoreScripts`; whether `npm_config_ignore_scripts` is inherited was not tested. Owner test (throwaway local repo with a harmless `prepare` that writes a marker file): `npm install --package-lock-only --ignore-scripts --no-audit --no-fund "git+file:///<abs-path-to-test-repo>"` in a temp dir, then check for the marker. Use `--allow-git=none` regardless |
| RS25 | `npm config ls --json` is a flat key → value object that includes project `.npmrc` scope registries (`@scope:registry`) and env overrides, and omits `//host/:_authToken`; `npm config get registry` prints the bare value | **VERIFIED** | `npm_config_probe.txt` |
| RS26 | Unknown name under `--package-lock-only`: exit 1, `npm error code E404` + `404 Not Found - GET https://registry.npmjs.org/<name> - Not found`, no files written; `--json` also prints `{"error":{code,summary,detail}}` on stdout | **VERIFIED** | `npm_notfound_lock_only.txt` |
| RS27 | `uv pip install --dry-run --no-build <name>` (in a venv) exits 0 with empty stdout and stderr `Resolved N package(s) in …` / `Would install N package(s)` / ` + name==version` | **VERIFIED** | `uv_pip_install_dry_run.txt` |
| RS28 | uv not-found: exit 1, stderr `error: No solution found when resolving dependencies` + `  cause: Because X was not found in the package registry and you require X, ...` | **VERIFIED** | `uv_pip_install_dry_run.txt`, `uv_pip_compile.txt` (this covers the subject of installers.md I19 for uv; I19 itself was not edited). Exact wording is for `uv pip install` / `uv pip compile`. `uv lock` / `uv add` say "...and your project depends on X, we can conclude that your project's requirements are unsatisfiable" (`uv_project_add_lock.txt`), so match on "was not found in the package registry" |
| RS29 | uv's dry run fetches only the simple page and the `.whl.metadata` and installs nothing | **VERIFIED** | `-v` log with a fresh cache |
| RS30 | `uv pip compile --no-build --no-header --no-annotate -` prints `name==version` lines on stdout (with `--emit-index-url`, an `--index-url <url>` header line first) and `Resolved …` on stderr; nothing written | **VERIFIED** | `uv_pip_compile.txt`. `--format pylock.toml` exists (help) but was not run |
| RS31 | `uv add --no-sync --no-build <name>` edits pyproject.toml and writes `uv.lock` (`[[package]] name/version/source = { registry = … }` + sdist/wheel url/hash/size/upload-time) without creating `.venv`; on failure pyproject is left unchanged | **VERIFIED** | `uv_project_add_lock.txt` |
| RS32 | `uv lock --dry-run` exists in 0.13.16 and writes nothing | **VERIFIED** | help + probe |
| RS33 | uv docs say `--no-build` means "resolving will not run arbitrary Python code" | **UNVERIFIED** | tested and false: that sentence is not in the docs or help. The docs say first-party packages and editable requirements "will still be built" and "their build backends may run arbitrary Python code" |
| RS34 | uv has no documented command that prints effective configuration | **VERIFIED** | `uv help` command list, `uv config` → unrecognized subcommand, configuration-files docs. Hidden `--show-settings` works (Debug structs, undocumented, so no stable format) |
| RS35 | `--no-build` stops uv from building local path sources (editable and non-editable) during `uv lock` / `uv pip install` | **VERIFIED** | `uv_no_build_path_sources.txt` ("Building source distributions for `X` is disabled"), for dynamic-metadata path deps only |
| RS36 | `--no-build` does NOT stop uv from building the first-party (root/workspace) project in `uv lock` / `uv add` | **VERIFIED** | probe (root with dynamic metadata reached `build-system.requires`) + docs "First-party packages ... will still be built" |
| RS37 | `--no-build` stops uv from building git sources (`[tool.uv.sources] x = { git = … }`) | **UNVERIFIED** | not probed (it needs a real clone); the docs do not say explicitly. Owner test: in a temp project with `dependencies=["x"]` and `[tool.uv.sources] x = { git = "<git URL of a throwaway repo with dynamic version and a nonexistent backend>" }`, run `uv lock --dry-run --no-build` and expect "Building source distributions for `x` is disabled" |
| RS38 | uv builds editable requirements even with `--no-build` | **UNVERIFIED** | the docs say it "may", but in 0.13.16 an editable path dependency (`uv lock`, `uv pip install -e`) was refused. Treat editables as able to run code anyway |
| RS39 | pip accepts `--` before the requirement names in the RS1 command, and the report is unchanged; with one unknown name among several, stderr carries `ERROR: No matching distribution found for <name>` and stdout is empty (exit 1) | **VERIFIED** | `pip-25.3_double-dash_and_missing_probe.txt` (2026-12-17, during R2) |
| RS40 | `uv pip compile --no-build --no-header --no-annotate --no-config -` with names on stdin prints `name==version` on stdout and `Resolved …` on stderr; for an unknown name it exits 1 with `Because <name> was not found in the package registry` | **VERIFIED** | `uv-0.13.16_compile_probes.txt` (2026-12-17, during R2). No sdist-only project was found to probe the `--no-build` failure text, so any other failure is treated as unresolved |

### Verifier pass (2026-12-17)

An independent re-check opened every fixture cited by a VERIFIED claim and did the following:
- Compared all 334 numbered pip source lines in `pip_source_excerpts.txt` with the installed pip 25.3 files, and all 296 numbered npm doc/source lines in `npm_docs_and_source_excerpts.txt` with the bundled npm 11.9.0 / pacote 21.1.0 files. There were 0 mismatches.
- Re-fetched Warehouse `metadata.py` / `legacy.py` from `main` (HTTP 200, 19181 / 82213 bytes). They match the excerpts, and commit `597ae0c7a125` is dated `2026-10-01T18:45:36Z` and touches both files.
- Re-fetched the five pip docs pages (all v26.3.1, HTTP 200) and the four uv docs pages. Every quoted phrase was found.
- Re-ran probes, all in new temp dirs:
  - pip report with and without `--quiet` (RS1, RS4, RS5)
  - in-process format control (RS12, RS13)
  - link-requirement builds with a backend that does not exist (RS7–RS9)
  - npm lock-only, `--dry-run --json` and `EALLOWGIT` (RS18, RS19, RS21, RS22)
  - `uv pip compile` and `--show-settings` (RS30, RS34)
  - `uv lock --no-build` on a path source and on a dynamic root (RS35, RS36)

  The results matched the fixtures. New evidence was appended to `pip_format_control_probe.txt`, `pip_dryrun_vv_idna.txt`, `pip_notfound_report.txt` and `uv_help_and_docs_excerpts.txt`.
- Corrections:
  - A2(b) misstated where format control is used.
  - RS10 is now worded as a statement about Warehouse source.
  - RS28 now notes that `uv lock`/`uv add` word the error differently.
- No signed URLs, e-mail addresses or user names were found in the fixtures. The only token is the deliberately fake `zz-fake-token-not-a-secret`.

## Recommended resolver invocation per tool

All three tools should run in a new, empty temp directory created by Slopguard, never in the user's project. Pass only names and version specifiers: reject or pre-flag direct URLs, local paths, VCS specs and `-r`/`-c` files before calling the resolver (RS7, RS8, RS13).

**pip** (verified argv):
```
python -m pip install --dry-run --ignore-installed --only-binary :all: --report - --quiet --disable-pip-version-check -- <name>[<spec>] ...
```
- Writes: pip's HTTP cache only (temp dirs are removed). Fetches: `/simple/<name>/` and PEP 658 `.whl.metadata` per candidate (RS3, RS4).
- Read the JSON on stdout. The exit code is 1 with empty stdout when any name is missing, so query names one at a time, or retry without the missing one (RS14).
- `--only-binary` on the CLI beats `PIP_NO_BINARY` and config (RS12). It does **not** protect against URL, path or VCS requirements, or URL dependencies from non-PyPI indexes (RS7, RS8, RS9).
- Still unproven: behaviour on indexes without PEP 658 metadata (whole wheel downloaded?) and whether `--isolated` changes the `PIP_CONFIG_FILE` handling seen in A6.

**npm** (verified argv), in a temp dir containing only a minimal `package.json`:
```
npm install --package-lock-only --ignore-scripts --no-audit --no-fund --allow-git=none <name>[@<range>] ...
```
- Writes: `package.json`, `package-lock.json` (read `packages["node_modules/<name>"].resolved/integrity/version`), the npm cache and a debug log. Fetches: full packuments only, no tarballs (RS18–RS20).
- A temp dir does not see the user's project `.npmrc`. To match their registries, read `npm config ls --json` in the user's project (scope registries included, tokens omitted, RS25) and pass `--registry` / `--@scope:registry=...` explicitly, or copy the `.npmrc`. Copying would also copy any tokens it contains.
- Do not use `--dry-run --json` as the resolver, because its stdout is not pure JSON and has no URLs (RS21).
- Still unproven: whether git `prepare` can run without `--allow-git=none` (RS24). Keep `--allow-git=none`. Remote tarball (`https://…tgz`) and `file:` specs were not probed.

**uv** (verified argv), in an empty temp dir with names on stdin:
```
uv pip compile --no-build --no-header --no-annotate --emit-index-url -
```
- Writes nothing in the dir (stdout only) and uses uv's cache. Fetches: simple pages and `.whl.metadata` (RS29, RS30). For per-file URLs and hashes, `--format pylock.toml` or `--generate-hashes` may help, but neither was run.
- Alternative: `uv pip install --dry-run --no-build <name>` against a throwaway `uv venv`. Parse stderr ` + name==version` (RS27).
- **Do not** run `uv add` / `uv lock` (even with `--no-build`, `--no-sync` or `--dry-run`) inside an untrusted project, because the root project is still built (RS36). Inside a temp project with no `[build-system]` they are fine (RS31, RS32).
- uv reads `pyproject.toml`/`uv.toml` from the cwd **and parent directories**, and there is no documented way to print effective settings (RS34). Choose deliberately between `--no-config` (ignores the user's index config) and the default (inherits whatever config sits above the temp dir).
- Still unproven: git sources under `--no-build` (RS37) and editable builds (RS38).

## Decisions taken in code (R2, 2026-12-17)

`packages/slopguard/src/slopguard/adapters/resolvers/` implements the recommendations above;
ADR 0008 amendment 2 records the design. Choices beyond the recommendations:

- uv resolves with `uv pip compile --no-config` (the "deliberate choice" above). The user's uv
  index settings are found by the fast parse (configuration files and `UV_*` variables), and
  any of them skips resolution, so ignoring configuration here cannot hide an index.
- One unknown name does not void the whole resolution (RS14). The resolver retries up to four
  times without the names the tool reports as missing, and those names are listed as
  unresolved.
- npm runs from a throwaway copy, and only the lockfile it writes is read. Lockfile entries
  that are links, workspace folders or `file:` copies are local (the check reports them from
  package.json). An alias's real name comes from the entry's `name` field.
- Every failure leaves something unresolved (the project `.` when no named requirement explains
  it). Garbage, truncated or unexpected output is never read as "nothing to install". A contract
  test holds every resolver to this.


## Bypass review round 1: npm (2026-12-17)

Facts behind the fixes for findings R1-r1-1, R1-r1-4, R1-r1-5 (npm half), R2-r1-2, R2-r1-3,
R2-r1-4, R2-r1-5 and R2-r1-7. Sources are npm 11.9.0's bundled packages (paths relative to
`C:/Program Files/nodejs/node_modules/npm/node_modules/`) and offline probes with
`zz-slopguard-probe-*` names only, recorded in
`fixtures/resolvers/npm-11.9.0_bypass_round1_probes.txt` (P1-P6). Nothing was installed.

| ID | Fact | Source |
|---|---|---|
| BN1 | npm-package-arg 13.0.2 tests the **whole** argument first: `isURL` (`^(?:git[+])?[a-z]+:`) and `isGit` (`^[^@]+@[^:.]+\.[^:]+:.+$`), then a name part with slashes or a tarball suffix (unscoped). A version part then goes: file spec (`file:` or `^(?:[.]\|~[/]\|[/\\]\|[a-zA-Z]:)` on Windows) → `npm:` alias (case-insensitive; the target must be a named registry spec, no nested alias) → hosted git → URL → slashes or `.tgz`/`.tar.gz`/`.tar` → registry: a semver range (loose), else a tag that `encodeURIComponent` leaves unchanged, else `EINVALIDTAGNAME`. So `react@evil.example:u/r` and `react@1.0.0:x` are git, `react@vendor.tar` a file, `react@C:/x` and `@bad scope/x` folders | `npm-package-arg/lib/npa.js:14-57,79-114,233-275`; probe P6 |
| BN2 | hosted-git-info 9.0.2 only reads a spec as GitHub shorthand when it has a `/`, and cannot parse a URL out of text with neither `:` nor `//`; so a version part without `/`, `\`, `:` or `@` that is not a file spec is never git | `hosted-git-info/lib/from-url.js` (`isGitHubShorthand`), `lib/parse-url.js` (source reading) |
| BN3 | ini 6.0.0 `decode` splits lines on `/[\r\n]+/` (a lone CR ends a line), skips `^\s*[;#]` lines, reads `key = value` with `^([^=]+)(=(.*))?$`; `unsafe` trims (JavaScript trim, so a BOM is removed), JSON-decodes a quoted part (single quotes are stripped first), and cuts an unquoted part at the first unescaped `;` or `#`; `key[]` appends to an array named `key`; values `true`/`false`/`null` become JSON values; a `[section]` becomes a key holding an object | `ini/lib/ini.js` `decode`, `unsafe`, `isQuoted` |
| BN4 | @npmcli/config 10.6.0 runs `envReplace` on every **key** (`#loadObject`, `index.js:591`) and on string values (`parse-field.js`). `env-replace.js`: `${VAR}` with VAR unset stays as written, `${VAR?}` becomes `''`; an odd run of backslashes escapes the expression. (The review decision said "unset → ''" for both; slopguard follows the source, and counts a key that still holds `${` as a source.) | `@npmcli/config/lib/index.js:565-600`, `lib/env-replace.js`, `lib/parse-field.js` |
| BN5 | `npm_config_*` variables (prefix case-insensitive, empty values skipped) become keys with `_` → `-` except the first character, lower-cased; `//host/:x` keys are left as they are | `@npmcli/config/lib/index.js:348-362` |
| BN6 | Config files load project → user → global. The global file defaults to a getter, `<prefix>/etc/npmrc`, for whatever prefix is in effect; a project `.npmrc` setting `prefix` logs "prefix cannot be changed from project config" but still moves the global file, and npm then applies its `registry` | `index.js:246-320,638-653`; probe P3 |
| BN7 | Defaults: `registry` `https://registry.npmjs.org/`; `proxy`, `https-proxy`, `ca`, `cafile`, `cert`, `key` null; `noproxy` `''` (`[""]` in `config ls --json`); `strict-ssl` true; `offline`, `prefer-offline` false; `userconfig` `~/.npmrc`; `cache` `%LOCALAPPDATA%/npm-cache` on Windows (else `~/.npm`). `http-proxy` has no definition and is absent from `config ls --json`. An empty Boolean value means true | `@npmcli/config/lib/definitions/definitions.js:83-85` and the definitions named; `parse-field.js`; probe P1 |
| BN8 | npm's local prefix is the nearest folder, from the cwd upwards, holding `package.json` or a `node_modules` folder (else the cwd); from there npm keeps walking up and moves the prefix to a workspace root whose expanded workspaces include it. `.npmrc` is read from that prefix | `index.js:659-752` (`loadProjectConfig`, `loadLocalPrefix`); probe P2 (`npm prefix`) |
| BN9 | `npm config ls --json` run inside a workspace member exits 1 with `{"error":{"code":"ENOWORKSPACES",...}}` on stdout; run at the workspace root it works | probe P2 |
| BN10 | `--cache=<dir>` on the command line overrides a project `.npmrc` `cache` (no project cache folder is created or read); `offline=true` from project config still makes the run `only-if-cached` (`ENOTCACHED`) even with `--prefer-online` | probe P4 |
| BN11 | npm exports its configuration to the scripts it runs, including `npm_config_cache`, `npm_config_userconfig` and `npm_config_globalconfig` with their **default** values, plus `npm_config_prefix` | `@npmcli/config/lib/set-envs.js`; probe P5 |
| BN12 | `@npmcli/map-workspaces` expands workspace patterns with glob (braces, extglob; `dot: false`), ignoring `**/node_modules/**` | `@npmcli/map-workspaces/lib/index.js:96-131`; finding R2-r1-2 |
| BN13 | arborist installs a locked package from its `resolved` URL as is (`reify.js` `#extractOrLink`): nothing checks that the tarball is the package the entry names; only the registry host is rewritten | finding R2-r1-3 evidence (`@npmcli/arborist/lib/arborist/reify.js` ~690-725, probe `probe_lock/`) |
| BN14 | npm reads the `package.json` of a `file:` / link target even when a lockfile exists, and resolves that folder's registry dependencies | finding R2-r1-5 evidence (`probe_file/`) |

### Decisions taken in code (bypass round 1, npm)

- `adapters/parsing/npm_spec.py` follows BN1 and denies by default: a version part names a
  registry package only if it is a semver range or a plain tag; git, URL, tarball and folder
  specs are direct references; anything else is an UNCHECKED issue. package.json dependencies
  go through the same reader.
- `adapters/parsing/npm_config.py` holds the one list of package-source keys (registry and
  `@scope:registry`, proxy, https-proxy, http-proxy, noproxy, strict-ssl=false, ca, cafile, cert,
  key, userconfig, globalconfig, cache, offline, prefer-offline). The `.npmrc` scan reads files
  as BN3/BN4 say; `prefix` in a project `.npmrc` (not the user's own) is a source too (BN6). The
  environment scan compares path settings with npm's defaults (BN11). The resolver compares
  every key of `npm config ls --json` with BN7's defaults (`globalconfig` with
  `<prefix>/etc/npmrc`); an `error` object there is never read as the default configuration.
- The resolver works from npm's local prefix (BN8); when `config ls` answers ENOWORKSPACES
  (BN9) it uses the one folder above that declares workspaces, and skips resolution if there
  are none or several. It copies every package.json below the root (not node_modules or .git;
  a symlinked package.json, more than 500 manifests or 20000 folders fail closed; a linked
  folder fails closed when workspaces are declared, unless it is below a dot-folder and no
  pattern has a dot), and runs npm with `--cache=<fresh temp dir> --prefer-online` (BN10).
  ENOTCACHED is never "network down".
- Dependencies on local folders or tarballs (`file:`, `link:`, a path, a tarball) in any copied
  package.json are unresolved (DIRECT); a lockfile link to a folder whose package.json is not in
  the copy voids the lockfile (fail closed). This replaces the R2 rule above that dropped link
  entries silently.
- Lockfile entries on a registry host (`registry.npmjs.org`, `registry.yarnpkg.com`) must point
  at `/<name>/-/<basename>-<version>.tgz` of the entry's real name (alias target) and version
  (BN13): in the resolver a mismatch voids the lockfile, in the fast parse it is an UNCHECKED
  issue. The fast parse also names an alias's real package and reports other download hosts as
  SOURCE, as the resolver already did.

## Bypass review round 1, re-check: npm (2026-12-17)

Facts behind the fixes for the variants an independent re-check of the npm fixes found still
open. Sources as above (npm 11.9.0's bundled packages, paths relative to
`C:/Program Files/nodejs/node_modules/npm/`) and offline probes with fake names only, recorded
in `fixtures/resolvers/npm-11.9.0_bypass_round1b_probes.txt` (L1-L3). Nothing was installed.

| ID | Fact | Source |
|---|---|---|
| BN15 | arborist installs a locked node as `<name>@<resolved>` (npm-package-arg reads `resolved` like a spec: `file:`, a path, a tarball, git, GitHub shorthand); only a `resolved` whose hostname is `replace-registry-host` (default `registry.npmjs.org`, any protocol) is moved to the configured registry; with no `resolved` it fetches `<package name>@<version>` from the registry | `node_modules/@npmcli/arborist/lib/arborist/reify.js:677-735` (`#extractOrLink`), `:792-830` (`#registryResolved`), `arborist/index.js:126-128` |
| BN16 | `npm install --package-lock-only` keeps a lockfile entry whose `resolved` is `file:vendor/x.tgz`, `./vendor/x.tgz`, `vendor/x.tgz`, `user/repo` or `git@github.com:user/repo.git` for a `^1.0.0` dependency (exit 0, offline, `--allow-git=none`): it rewrites `vendor/x.tgz` and `user/repo` as `git+ssh://git@github.com/...` (GitHub shorthand) and `./vendor/x.tgz` as `file:vendor/x.tgz` | probe L1 |
| BN17 | `loadLocalPrefix` walks up from the local prefix and stops at the **first** folder whose package.json workspaces, expanded by map-workspaces, include the prefix; a nearer folder that declares workspaces without it is passed over. `npm prefix` prints that folder from inside a member (it ignores the implicit workspace, `base-cmd.js:6`), while `npm config ls` there fails with ENOWORKSPACES (`commands/config.js:94`, `lib/npm.js:234-247`) | `node_modules/@npmcli/config/lib/index.js:691-752`, `lib/commands/prefix.js`; probe L2 (`L2`, `L2b`) |
| BN18 | map-workspaces (glob, `**/node_modules/**` ignored) finds a member whose manifest is named `Package.json` on Windows, and a member under a dot-folder only when a pattern names that folder (`.git/*`, `.hidden/*`; `pk/*` does not match `pk/.dot`) | `node_modules/@npmcli/map-workspaces/lib/index.js:96-131`; probe L2 (`L3`, `L4`, `L6`) |
| BN19 | `overrides` apply to the whole tree: a key is read with npm-package-arg (`name` or `name@spec`); a string value, or `"."` in an object, replaces the spec of every edge to that name; an object without `"."` overrides with the key's own spec; `$name` copies the spec of a root dependency (else of the dependent package's own) | `node_modules/@npmcli/arborist/lib/override-set.js:1-40`, `lib/edge.js:205-228` |
| BN20 | @npmcli/config reads each config file whole (`readFile(file, 'utf8')`), so a setting after any amount of comments applies | `node_modules/@npmcli/config/lib/index.js:636-650` |

### Decisions taken in code (bypass round 1, re-check, npm)

- **Lockfile sources** (BN15, BN16): an entry whose `resolved` is not on a registry host
  (`registry.npmjs.org`, `registry.yarnpkg.com`; missing or empty means the registry) is a
  direct reference. The resolver leaves it unresolved (reason DIRECT, so `on_unresolved` blocks
  it by default) and no longer drops `file:` entries; the fast parse reports a
  `DirectReference` (kind from npm-package-arg's reading; a lockfile v1 source written as the
  `version` counts too) instead of the entry's name, and an UNCHECKED issue when the shape is
  not recognised. Another http(s) host stays a SOURCE finding in the fast parse, as before. A
  link to a folder inside the project stays allowed; in the fast parse a link out of it is a
  direct reference.
- **Workspace root** (BN17): when `npm config ls` answers ENOWORKSPACES, the resolver asks npm
  (`npm prefix` in the same folder) and uses the answer only if it is a folder above the
  member; `npm config ls` must then work there. Otherwise every requirement is unresolved
  (fail closed); before, resolution was skipped and the install went ahead.
- **The copy** (BN18, BN14): without workspaces nothing is walked: the root manifests are
  copied, plus the package.json of each local folder dependency (or override) inside the
  project, transitively. With workspaces the walk skips node_modules and every dot-folder no
  pattern names (a dotted glob segment names them all), matches `package.json`
  case-insensitively, and fails closed on two names that differ only in case, on a linked
  folder it would enter, and on the existing caps.
- **Overrides** (BN19): read with the npm spec reader in the fast parse (nested objects, keys'
  own specs; `$name` is read where that dependency is declared); local, git and URL sources are
  direct references, unreadable entries UNCHECKED. The resolver treats an override's local
  source like a local dependency.
- **Config size** (BN20): a config file longer than the 256 KiB cap (`.npmrc`, `.yarnrc`,
  pip.ini/pip.conf, uv.toml, pyproject.toml read for uv) is UNCHECKED (exit 3), never read in
  part.

## Bypass review round 1 (pip and uv, 2026-12-17)

Facts behind the fixes for findings R2-r1-1 and R2-r1-6 (option facts: option-tables.md BR1-BR8).
The real-tool probes were run by the review's verifier, offline, with metadata-only fake wheels
named `zz-slopguard-probe-*` (`python -m pip install --dry-run --no-index --find-links <dir>
--only-binary :all: --report -`).

| ID | Claim | Verdict | Notes |
|---|---|---|---|
| RS41 | pip's dry run honours a pin: `zz-slopguard-probe-pin==1.0` resolves to 1.0 plus its old dependency `zz-slopguard-probe-olddep`, while the bare name resolves to 2.0 with no dependency. So resolving names without their specs can check a different dependency set from the one installed | **VERIFIED** | review verification of R2-r1-1 (`R2-verify/v1.py`); `idna==1.0` is sdist-only on PyPI (RS15), so a pin can also select a build |
| RS42 | A `-c` constraints file pins the same way (`-c cons.txt` with `pin==1.0` gives 1.0 + olddep), and `--pre` selects a pre-release (`3.0rc1` with its own dependency `zz-slopguard-probe-predep`) | **VERIFIED** | review verification of R2-r1-6 (`R2-verify/v6.py`) |
| RS43 | pip and uv take a whole PEP 508 requirement on the command line or stdin (`name[extra]<3,>=2; python_version >= "3.8"`); pip skips a requirement whose marker is false for its environment | **VERIFIED** for pip (source: `resolution/resolvelib/factory.py:480`, "Ignoring %s: markers '%s' don't match your environment"); uv: PEP 508 input on stdin, not probed with markers | `packaging` normalises the text slopguard passes on (`tests/unit/test_bypass_round1_pip.py` round-trips it, property test) |

Decisions taken in code (ADR 0008 amendment 3):

- The resolver is asked for every requirement as written (pins, ranges, extras, markers), from
  the command line, `-r` files and project files, duplicates dropped. Assessment still merges
  them by name. Two specs for one name that cannot both hold make the tool fail, and every
  requirement is then unresolved (blocked by default). Lockfile entries carry no version, as
  before, so a lockfile never pins the resolve.
- Resolution options (role `resolution` in the option tables) and `-c` files (absolute paths,
  after the fast parse found no option line or direct reference in them) are passed on. Build
  constraint files are not: they constrain build dependencies only.
- `pip config list` keys that make pip read, build or run more than the command shows
  (`requirement`, `editable`, `constraint`, `group`, `build-constraint`, `no-binary`,
  `python`) stop the install; `proxy`, `cert` and `client-cert` skip resolution like an index.

## Bypass review round 1, re-check (pip and uv, 2026-12-17)

Facts behind the re-check fixes (option facts: option-tables.md BR9-BR14; probes:
`fixtures/resolvers/uv-0.13.16_bypass_round1b_probes.txt`; regressions:
`tests/unit/test_bypass_round1b_pip.py`).

| ID | Claim | Verdict | Notes |
|---|---|---|---|
| RS44 | The uv resolver runs `uv pip compile --no-config` in an empty temp dir, so no `uv.toml` or `[tool.uv]` setting reaches it, while `uv pip install` and `uv add` in the project apply them (`constraint-dependencies`, `override-dependencies`, `prerelease`, `resolution`, `no-binary`, `dependency-metadata` change the result) | **VERIFIED** | `adapters/resolvers/uv.py` `FLAGS`; probes BR10 |
| RS45 | Environment variables reach the resolver: the child process inherits them (`process.py`, `env=None`) and `uv pip compile` reads the resolution ones (BR13); `UV_NO_BINARY` is not among them and cannot be, since the resolver runs with `--no-build` | **VERIFIED** | BR12, BR13 |
| RS46 | A direct reference (`name @ URL`, `-e path`, a VCS URL; npm git, URL, tarball and folder specs) is never resolved, even when the resolver runs: `split` makes it unresolved (`DIRECT`). Before the re-check, a skipped resolution (a package source, `--offline`, no network, the tool or a resolver missing) left it a mere warning, so `npm install --strict-ssl express@evil.example:u/r` ran with exit 0 | **VERIFIED** | `adapters/resolvers/common.py` `split`; `application/install.py` before this change; re-check finding (item 4) |

Decisions taken in code (ADR 0008 amendment 3, re-check):

- uv configuration the resolver does not see is refused (UNCHECKED, exit 3) rather than
  forwarded; proxy, insecure-host and PyTorch-index settings are sources. The key list and the
  reasons are in option-tables.md ("Bypass review round 1, re-check").
- In resolver mode a skipped resolution still makes every direct reference unresolved, with the
  reason "resolution was skipped, so not checked", so `resolver.on_unresolved` (block by
  default) decides, exactly as when the resolver runs. This holds for every reason the resolver
  does not run: a package source, `--offline`, no network or a timeout, the tool not on PATH,
  no resolver for the tool (pnpm, yarn). `--parse-only` keeps the direct reference a warning
  (blocked with `--strict`). Named registry packages still install with a notice, as before.

## Bypass review round 1, second re-check (npm, 2026-12-17)

| ID | Claim | Status | Source |
|---|---|---|---|
| BN21 | A package-lock entry with no `resolved` is fetched as `${name}@${version}`; when `version` is a path or git spec (`file:vendor/x.tgz`, `github:u/r#sha`) npm installs from there, and `npm install --package-lock-only` writes such an entry back unchanged | **VERIFIED** | npm 11.9.0 `@npmcli/arborist/lib/arborist/reify.js` (fetch of `${node.package.name}@${node.version}` when `resolved` is null, lines 690-696); offline re-check probe (arborist `loadVirtual` keeps the node, `*` edge valid) |
| BN22 | npm's workspace glob matches a dot-folder for a single-character class holding a dot (`[.]hidden/*`, `packages/[.]x`) | **VERIFIED** | offline re-check probe with npm 11.9.0 `@npmcli/map-workspaces` (`[["h","ws\\.hidden\\x"]]`) |

Decisions (ADR 0008 amendment 3, second re-check): the resolver reads an entry's install source as `resolved`, or else a `version` that is a path or git spec (`npm_lock.install_source`), so such entries are unresolved (DIRECT) like an off-registry `resolved`. The workspace walk enters every dot-folder when any pattern segment is a glob holding a dot anywhere, not only at its start.


## Bypass review round 2 (2026-12-17)

Facts behind the fixes for findings R2-r2-1 (a network word in a warning) and R2-r2-2 (npm and
node_modules). Sources: pip 26.3.1 in the repository venv
(`.venv/Lib/site-packages/pip/`), npm 11.9.0's bundled packages (paths relative to
`C:/Program Files/nodejs/node_modules/npm/node_modules/`), uv 0.13.16, and offline probes with
fake `zz-slopguard-probe-*` names recorded in `fixtures/resolvers/bypass_round2_probes.txt`
(N1-N5): the index or registry was `127.0.0.1:9` (refused) or `10.255.255.1` (unroutable), and
npm ran `--offline` with a fresh cache. Nothing was installed. Regressions:
`tests/unit/test_bypass_round2_npm.py`.

| ID | Fact | Status | Source |
|---|---|---|---|
| RS47 | When the index cannot be reached, each tool says so in its own failure lines. pip: urllib3's `WARNING: Retrying (Retry(total=N, ...)) after connection broken by '<NewConnectionError\|ConnectTimeoutError\|ReadTimeoutError\|NameResolutionError\|ProxyError\|SSLError\|ProtocolError>(...)'` once per retry (pip sets its vendored loggers to DEBUG under `--quiet`, so the warnings show), then `ERROR: No matching distribution found for X`; a failed download ends with `ERROR: Could not install packages due to an OSError: HTTPSConnectionPool(...)`. uv: `error: Request failed after 3 retries` with `cause:` lines `error sending request for url (...)`, `client error (Connect)`, `tcp connect error` or `operation timed out` (older uv writes `Caused by:`). npm: `--json` prints `{"error": {"code": "ECONNREFUSED", ...}}` on stdout and `npm error code ECONNREFUSED` heads stderr | **VERIFIED** | probes N1-N4; pip `_internal/utils/logging.py:312` (`vendored_log_level`), `_internal/index/collector.py:298-381` (fetch failures logged at debug), `_vendor/urllib3/connectionpool.py:875` |
| RS48 | Text an install controls reaches the tools' stderr only inside a line, after the tool's own words: pip warns `WARNING: <name> <version> does not provide the extra '<extra>'` and uv `warning: The package ... does not have an extra named ...` on a run that **succeeded** (exit 0, full output); pip's `Could not find a version that satisfies the requirement <req>` shows the name and spec but not extras or markers; npm warns `npm warn Unknown project config "<key>"` for every unknown `.npmrc` key on every run. Names, extras, markers and specs reach the tools without line breaks (`PackageRef` and `VersionSpec` refuse control characters), so none of it can start a line | **VERIFIED** | finding R2-r2-1 and its verification (pip 25.3 and 26.3.1, uv 0.13.16, npm 11.9.0 probes); probe N1; `domain/package.py` |
| RS49 | With `retries = 0` (pip config or `--retries 0`) a pip run without network prints no retry warning, only `Could not find a version` / `No matching distribution`: nothing then tells it from a missing package | **VERIFIED** | probe N1b |
| BN23 | `buildIdealTree` loads the actual tree (`loadActual`) when no lockfile was loaded (`!root.meta.loadedFromDisk`, not global, not `update --all`), keeps every installed package whose version satisfies its edge, and queues every node with a missing or invalid edge, so npm fetches the dependencies declared in an installed package's own package.json | **VERIFIED** | `@npmcli/arborist/lib/arborist/build-ideal-tree.js:303-347`; probe N5 (`no-lock`: npm wants `-evil`) |
| BN24 | A lockfile is loaded (`loadedFromDisk`) when the text of npm-shrinkwrap.json, or if that is empty or missing package-lock.json, is not empty and parses (parse-conflict-json, which drops a BOM and mends merge conflicts). An empty file, `{`, `null`, or a bad npm-shrinkwrap.json beside a good package-lock.json leave npm with no lockfile, so it builds on node_modules; `[]`, `1` and `{}` load | **VERIFIED** | `@npmcli/arborist/lib/shrinkwrap.js:384-395` (`loadFiles`), `:425-478` (`load`); probe N5 |
| BN25 | `loadActual` lists `node_modules` of the root, of each workspace member and of each link target (`#loadFSTree`), and skips names starting with a dot, also inside a scope (`/^(@[^/]+\/)?\./`). The hidden lockfile `node_modules/.package-lock.json` is read only there, and only if it is newer than every folder and every entry it lists is on disk; then the installed packages' data comes from it instead of their package.json. Alone (no package folder) it is rejected and changes nothing | **VERIFIED** | `arborist/load-actual.js:114-200`, `:337-353`; `shrinkwrap.js:130-180` (`assertNoNewer`); probe N5 (`hidden-only-*`, `only-dot-and-bin`) |
| BN26 | `package-lock=false` (config, `npm_config_package_lock`, `--no-package-lock`) makes arborist ignore the lockfile (`usePackageLock` false: `Shrinkwrap.reset`, then `loadActual`). `shrinkwrap` is the old name and sets `package-lock`. `--package-lock-only` forces `packageLock` true, so the resolver's own run always reads the lockfile, and `npm ci` always uses it | **VERIFIED** (source reading) | `@npmcli/config/lib/definitions/definitions.js:1519-1550,2094-2105`; `arborist/index.js:119`; `build-ideal-tree.js:284-299`; `lib/commands/ci.js:43` |
| BN27 | With a lockfile loaded, the ideal tree comes from the lockfile (`loadVirtual`), not from the installed packages' manifests: npm wanted nothing from a planted dependency; an old lockfile is filled in from the registry (`#inflateAncientLockfile`, `pacote.manifest`), not from disk | **VERIFIED** | probe N5 (`valid-lock`); `build-ideal-tree.js:673-750` |

### Decisions taken in code (bypass round 2)

- **A run is offline only if it failed** (R2-r2-1, RS47, RS48). `common._attempt` reads a run
  that exited 0 with its whole output, whatever its warnings say. Only a timeout, or a non-zero
  exit whose stderr holds the tool's own connection-failure line, skips resolution: pip's retry
  warning or download OSError, uv's `error:`/`cause:`/`Caused by:` transport lines, and for npm
  the `--json` error code (one of ENOTFOUND, ECONNREFUSED, ETIMEDOUT, EAI_AGAIN, ECONNRESET),
  or `npm error code X` when there is no JSON answer. Each pattern is anchored at the start of
  a line. Free-text words (`getaddrinfo`, `dns error`, `Failed to fetch`) no longer count.
  Changes: an HTTP 5xx from the index (uv `Failed to fetch` without a transport error) and pip
  with `retries = 0` (RS49) now fail closed (unresolved, blocked by default) instead of falling
  back; ENOTCACHED stays a failure.
- **`--strict` and a skipped resolution** (R2-r2-1). Under `--strict` a resolution skipped for
  any reason other than `--offline` or `--parse-only` (no network, a timeout, the tool not on
  PATH, no resolver for yarn or pnpm) adds an UNCHECKED issue, so the install stops (exit 3).
  A skip caused by a package source already blocks under `--strict` (exit 1) and adds nothing.
  Without `--strict` the fallback and its notice stay.
- **npm and node_modules** (R2-r2-2, BN23-BN27). When the install reads the project and npm
  would not build from a lockfile (none that loads, BN24, or `package-lock`/`shrinkwrap` off in
  npm's configuration or on the command line, BN26) while a `node_modules` folder npm reads
  (the root's, a workspace member's, a copied local folder's) holds an entry not starting with
  a dot (BN25), the resolver runs nothing and leaves every requirement, or the project,
  unresolved: "npm would build on the installed node_modules tree, which slopguard does not
  read; add a lockfile or remove node_modules". Mirroring the tree into the copy was rejected:
  the hidden lockfile and every installed manifest would have to be copied and capped, and npm
  would then read attacker-written metadata anyway. The lockfile test is stricter than npm (only
  a JSON object counts, as UTF-8). A loaded lockfile is trusted to make npm ignore the installed
  manifests (BN27).

## Bypass review round 2 (pip and uv, 2026-12-17)

Facts behind the fix for finding R2-r2-3 (dependencies taken from an installed distribution's
METADATA). Probes ran offline in a scratch project with a `uv venv --offline` environment,
fake installed `*.dist-info` folders (METADATA, INSTALLER, empty RECORD, no code) and the
metadata-only `zz-slopguard-probe-*` wheels of the review's verifier, via `--offline --no-index
--find-links`. pip facts are from the installed pip 26.3.1 source
(`.venv/Lib/site-packages/pip/_internal/`) and `python -m pip --python <probe venv>`; uv facts
from uv 0.13.16. Regressions: `tests/unit/test_bypass_round2_pip.py`.

| ID | Claim | Verdict | Notes |
|---|---|---|---|
| RS50 | `uv pip install` keeps an installed distribution that satisfies a requirement and follows the Requires-Dist of its installed METADATA: with `zz-slopguard-probe-a` planted in the project's `.venv` requiring `zz-slopguard-probe-planted`, `uv pip install --dry-run zz-slopguard-probe-a` prints `+ zz-slopguard-probe-planted==1.0`, while `uv pip compile` in an empty directory gives `a` and `hidden` (registry metadata) | **VERIFIED** | review verifier (`R2-verify/venvp`), re-run here, also with `--target` (a planted `tgt/` is followed the same way) |
| RS51 | `uv lock` (and so `uv add`, which locks and then syncs from the lockfile) ignores installed metadata: with the same planted `.venv`, `uv lock` writes `a` and `hidden`, never `planted` | **VERIFIED** | offline probe, `uv lock --offline --no-index --find-links` on a pyproject depending on `zz-slopguard-probe-a` |
| RS52 | pip follows installed metadata the same way, including extras and direct URLs: `pip install --dry-run --report -` without `--ignore-installed` installs `planted` for `a[socks]` when the installed `a` declares `planted; extra == "socks"`, and tries to fetch `file:///C:/nonexistent-zz/...tar.gz` when it declares `hidden @ <that URL>` (so a real URL would be downloaded and, being an sdist, built) | **VERIFIED** | `resolution/resolvelib/factory.py` (`_installed_dists`, `_get_installed_candidate`), `metadata/importlib/_dists.py` `iter_dependencies` (extras as marker contexts) |
| RS53 | `pip show` and `uv pip show` print only the names of a distribution's requirements (`Requires:`), with markers evaluated for `extra == ""`: extras, version specifiers and direct URLs are not shown. A name that is not installed is reported on stderr (`WARNING: Package(s) not found: x` / `warning: Package(s) not found for: x`); the exit code is 1 only when no name was found. pip prints through its logger, so a `quiet` setting in a pip config file empties the output | **VERIFIED** | `commands/show.py` (`search_packages_info`, `print_results`); uv probe. Why the fix does not use `show` |
| RS54 | `pip inspect` (report version `1`) lists every installed distribution with its raw `requires_dist`, from `iter_installed_distributions(local_only=False, skip=stdlib_pkgs)`, the set the resolver's factory uses, plus `environment` (the interpreter's `default_environment()` marker values). It reads only, needs no network and writes with `print_json`, unaffected by `quiet`; `FORCE_COLOR=1` adds no escape codes through a pipe | **VERIFIED** | `commands/inspect.py`, `metadata/_json.py`; probe |
| RS55 | `uv pip install --dry-run --no-build` refuses a direct URL in a dependency's metadata ("URL dependencies must be expressed as direct requirements or constraints") and builds nothing. It prints on stderr `Would install N package(s)` followed by ` + name==version` lines (` - name==version` for removals), or `Would make no changes`; `-q` hides all of it. Without any environment it fails (`No virtual environment found`, exit 2), as the real install does. It creates the empty `.venv/.lock` that every install takes | **VERIFIED** | offline probes |
| RS56 | `uv pip show` and `uv pip install` read `[pip] target`, `prefix` and `system` from `uv.toml`, so the environment depends on the project's configuration; `require-hashes = true` there refuses names without hashes unless `--no-require-hashes` is given | **VERIFIED** | offline probes (`uv.toml` in the probe project) |
| RS57 | Before this fix the pip resolver ran `which("pip")` for `pip3` and `python -m pip` commands, while the wrapper hands over to `which(argv[0])` (`adapters/commands/handover.py`); the two can be different interpreters, with different installed packages and site `pip.ini` | **VERIFIED** | `adapters/resolvers/pip.py` before this change |

Decisions taken in code (ADR 0008 amendment 4):

- After a successful resolve, each Python resolver looks at the environment the real command
  installs into, with the same program (`pip3`, `python -m pip`, a path), in the directory
  where the real command runs.
- uv: `uv pip install --dry-run --no-build --no-require-hashes` with the same requirements,
  resolution options, constraint files and environment options (`--python`, `--system`,
  `--target`, `--prefix`, `--user`, `--break-system-packages`, interpreter discovery flags), and
  without `--no-config` (RS56). Every `+` line is checked like a resolved package. Lines of
  another shape, a count that disagrees, or no summary fail closed; a failure leaves every
  requirement unresolved; a network failure skips resolution with the usual notice. `uv add`
  does not run it (RS51).
- pip: not a second dry run (it would build a planted direct URL, RS52) and not `pip show`
  (RS53), but `pip inspect` (RS54) and a walk of the installed requirements reachable from the
  resolved packages, with pip's rules: markers for the reported environment, the extras asked
  for, an installed version kept when the specifier contains it (and then followed). Installed
  packages kept that way are checked. A requirement with a direct URL, one that only a version
  the resolve did not choose satisfies, extras on a package that is not kept, or an unreadable
  requirement is unresolved (and its name is checked too). A failed, unreadable, truncated or
  timed-out `pip inspect`, or a walk over 4096 visits, leaves every requirement unresolved.
