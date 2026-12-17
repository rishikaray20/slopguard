# ADR 0008: Delivery surfaces (CLI, install wrappers, pre-commit, GitHub Action)

- Status: accepted
- Date: 2026-12-17

## Context

The guard is only useful if it runs before an install happens: when a developer or an agent types
`pip install`, when a manifest is committed, and when a pull request changes dependencies. Each of
those places needs a predictable contract: exit codes, a stable machine-readable report, and no
surprises such as network access when the user asked for none.

## Decision

1. **One CLI, `slopguard`**, with lazy imports so a fresh process starts in under 300 ms
   (docs/performance.md). Exit codes are documented in `--help`: 0 allow, 1 block, 2 warn (only with
   `--strict`), 3 error. argparse's own usage errors are remapped from 2 to 3, so 2 always means
   "warned".
2. **`slopguard check [files]`** reads manifests and lock files (default: the known names in the
   current directory) and reports in `text`, `json` (schema_version 1) or `sarif` (2.1.0, rules
   SG001 to SG005, validated in tests against the recorded schema). Every string that came from a
   registry, a model or a file name is sanitised before output (section 2 rule 6).
3. **Diff mode** (`--diff REV`) checks only names that are new since a git revision; the
   revision must exist (`git rev-parse --verify`) and must not look like an option. Files are read
   with `git show REV:path` through a fixed argv (no shell), with paths that cannot escape the
   repository.
4. **Install wrappers** (`slopguard pip install ...`, also `uv`, `npm`, `yarn`, `pnpm`) parse the
   command with the same parsers the research harness uses, read any manifest it references, and
   run the real installer only when nothing is blocked. The wrapper never downloads package code
   itself. On POSIX it `exec`s the installer; on Windows it runs it as a child process and
   returns its exit code.
   **Fail closed (added after the independent review).** A wrapped command that no install
   parser recognises is handed over only if it is on a list of verbs known to fetch nothing
   (`pip list`, `npm run`, `--version`, ...; `adapters/commands/passthrough.py`). Anything else
   (`pip download`, `npm create`, `yarn global add`, `uv tool install`, `uv sync`, global
   options before the verb) is refused with exit 3 and a message to run the tool directly.
   The wrapped tool's arguments are split off before argparse sees them, so
   `slopguard pip --version` reaches pip.
   **Second review round.** Global options before the verb (`pip -v install x`,
   `npm --prefix p install x`) are parsed rather than refused; names after `--` and combined
   short flags (`-Ur req.txt`) are read; option sets are per tool and verb (pnpm `-w` and
   `dlx -c` and `uv add --no-binary` are boolean), and an unknown flag is read as boolean so
   the next token is checked as a package. pip's long options are expanded the way optparse
   expands unique prefixes (`--extra-index=` is `--extra-index-url=`); an unknown or ambiguous
   pip option is refused. Runner commands (`npx`, `npm exec`, `pnpm dlx`) refuse any option
   before the package that is not documented, since npm reads a value for many configs.
   `--group [path:]name` reads that pyproject.toml, uv's `--requirements` is a manifest, and
   `npm install x` / `yarn add x` / `uv add x` also read the project's manifests (they
   install everything the project lists, not just `x`). Project files are looked up the way
   the tools do, in the nearest ancestor holding `package.json` / `pyproject.toml`
   (`adapters/commands/project.py`); `npm-shrinkwrap.json` is read for `npm ci` and
   `npm install`; a workspace root without a lockfile, a local path install of a
   setup.py-only project, and options that move the install to another project directory
   (`--prefix`, `-C`, `--dir`, `--cwd`, uv `--directory`/`--project`) are refused. npm's
   single-dash long options (`-registry=URL`) count as overrides. `pip install .` reads that
   project's `pyproject.toml` (dependencies, `[build-system] requires`, uv dev-dependencies). `--version`
   style flags pass only as the sole argument, and `config`/`get`/`uv version` are no longer
   handed over. The install is refused (exit 3) when a named requirements file is a URL or
   not a readable local file, when any part could not be parsed, or when an index or
   registry other than PyPI/npmjs.org is set on the command line (including `--@scope:registry`,
   `--userconfig`, uv `--config-file`), in the environment
   (`PIP_INDEX_URL`, `UV_DEFAULT_INDEX`, `npm_config_registry`, ...) or in config files
   (`pip.conf` read with pip's key normalisation, `uv.toml` and `[tool.uv]` parsed as TOML,
   `.npmrc`, `.yarnrc`, `.yarnrc.yml` with quoted keys;
   `adapters/commands/index_config.py`). Not covered: npm's global `$PREFIX/etc/npmrc`, uv
   `[tool.uv.sources]` URLs (these are direct references, which are checked as such), and
   tools' own config-file discovery rules beyond the listed paths.
   **Contact.** Any command that would go online requires `SLOPGUARD_CONTACT` (section 2 rule
   5) and exits 3 without it; the value must be an e-mail address or an https URL
   (`domain/contact.py`). `--offline` needs none, and the action's `contact` input is
   required unless `offline` is true.
5. **Project history.** The `lockfile_history` signal reads the names the project's manifests had
   at `HEAD`. Outside a git repository the signal is *unavailable* (left out of the score), rather
   than marking every package as new.
6. **`--offline`** swaps the HTTP transport for one that refuses every request and disables
   retries, so only cached answers are used. Unverifiable packages fall under
   `failure_modes.on_unavailable` (warn by default). They are never allowed silently.
7. **pre-commit hook** (`.pre-commit-hooks.yaml`) uses `language: system` with `entry: slopguard
   check`. A `language: python` hook would pip-install this repository's root, which is a virtual
   uv workspace whose dependencies would then be resolved *by name from PyPI*. For a
   package-hallucination guard, that is the wrong default. Users install slopguard first
   (`uv tool install slopguard`), which also pins the version they reviewed.
8. **Composite GitHub Action** (`action.yml`; composite, because it starts faster than a container
   action). Inputs `paths`, `policy`, `fail-on`, `sarif` (plus `diff-base`, `offline`,
   `contact`). It pins `astral-sh/setup-uv` by full commit SHA with `enable-cache: auto` (uv's
   cache; `auto` turns it off for release-like events) and runs `uv run --project
   "$GITHUB_ACTION_PATH" --package slopguard --locked`, so the action's own dependencies come from
   the committed `uv.lock` with hashes. `--project` keeps the caller's working directory (observed
   with uv 0.13.16). Inputs reach the shell only through environment variables (no `${{ }}` inside
   `run:`), which is the injection pattern zizmor checks for. When `sarif` is `"true"`, the action
   writes SARIF and uploads it with the SHA-pinned `codeql-action/upload-sarif`, even when packages
   are blocked, then fails the step with slopguard's exit code. The calling job needs `contents:
   read`, plus `security-events: write` only when SARIF upload is on
   (`docs/examples/slopguard-workflow.yml`).
9. **npm users** are served by the same Python CLI and action; there is no JavaScript
   re-implementation to drift out of sync.
10. **Exec.** On POSIX the wrapper `os.execv`s the resolved installer with the original argv, so
    signals and exit codes are the installer's own. Windows has no true exec (`os.exec*` spawns a
    new process and exits immediately, which breaks the console), so there it runs a child process
    and returns its exit code.

### Amendment 1 (refinement pass 1, R1): default-deny option tables

Three review rounds each found a new way past the wrapper's hand-written option lists
(abbreviated pip options, config-file registries, other target directories, workspace members).
Patching single cases does not close that class, so the option handling is now default-deny:

- **One table per tool and verb**, built from the tool's own `--help` captured as a versioned
  fixture (`docs/verification/fixtures/option-tables/`: pip 25.3 and 26.3.1, uv 0.13.16,
  npm 11.9.0 plus npm's bundled `config.md` for shorthands; yarn and pnpm from their official
  docs, UNVERIFIED until a binary can be probed). Every option is classified as harmless,
  takes-a-value (with a role when the value must be read: requirements file, constraints file,
  editable target, package to run, dependency group, input the fast parse cannot read),
  changes-package-source, changes-target (install location, or another project/workspace
  member), or forbidden (`npm exec --call`, `--node-options`, `pnpm dlx --shell-mode`: each
  runs code that can install anything). Options that name a local executable (`--git`,
  `--script-shell`) or a cache only take a value: they cannot add a name slopguard has not
  checked.
- **One parser** (`adapters/commands/options.py`) reads argv with that table the way the tool
  does: pip's optparse unique-prefix expansion against every name pip's own parser registers
  (hidden aliases included; expanding against the union of pip versions is safe, see the module
  docstring), clap's exact names (uv's hidden aliases come from its source at the same tag),
  nopt's single-dash long options, `--flag true|false`, `--color always` and `String` values that
  leave a following option alone, combined short flags where the tool allows them, pip's literal
  `-r=FILE` against clap's `-r FILE`, and npx's stop at the first positional. npm's table is every
  config key on every verb (nopt accepts them all). npm, pnpm and yarn prefixes of a known name
  are refused even with `--slopguard-allow-unknown`: nopt would expand them, and modelling its
  abbreviation rules exactly is riskier than asking for the full name. The shipped wrapper and the harness shim share it
  through `bootstrap/parsing.py`.
- **Unknown options** (including abbreviations the tool would expand but the table does not list)
  give exit 3 with a hint, unless the user passes `--slopguard-allow-unknown` (before the tool or
  among its options; never passed on). Each use is reported on stderr and appended to
  `$SLOPGUARD_HOME/allowed-unknown-options.jsonl`; the unknown option is then read as a flag, so the
  next word is checked as a package. Two cases stay refused even then: forbidden options, and any
  unknown option before the package npx would run (npx-cli may take the next word as that option's
  value, so the package cannot be identified). Unknown npm names that look like a registry or
  config file (`--@scope:registry`, `--regis`, `--userc`) are still classified as package sources.
- **Issue kinds** (`ports/parsing.py`): `unknown-option` and `forbidden-option` stop the install;
  `unchecked` (another project or workspace member, a requirement file option line, an
  unreadable config, PEP 723 input, `PIP_REQUIREMENT`) stops it in parse-only mode; `source` (an
  index, registry, find-links location or config file other than the public default, from the
  command line, environment or config files) is now a **warning** and blocks only with
  `--strict` (exit 1): slopguard's registry data cannot vouch for a private registry, but refusing
  every private-registry install made the wrapper unusable for those users.
- **Drift check**: `tests/unit/test_option_tables.py` diffs every fixture against its table and, when
  the tool is installed, the live `--help` too; a new or unclassified option in a tool upgrade fails
  the test suite.

## Consequences

- A blocked install leaves nothing installed and explains why on stderr.
- SARIF fingerprints (`slopguardFinding/v1`) are stable across runs, so code scanning tracks
  alerts instead of reopening them.
- The pre-commit hook needs slopguard on PATH; this is documented in the README.
- Live behaviour of the action on GitHub is not tested here (no credentials or runner): see
  DEFERRED.md.
