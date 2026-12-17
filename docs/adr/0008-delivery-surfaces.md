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

### Amendment 2 (refinement pass 1, R2): resolver mode for the install wrappers

The fast parse sees only what the command and the manifests name; the package manager then
installs whatever those names depend on. After the parse allows a command, the wrapper now asks
the real tool what it would install, without letting any package code run, and checks every
resolved name like a named one.

- **How each tool resolves** (facts in docs/verification/resolvers.md):
  - pip: `pip install --dry-run --report - --quiet --ignore-installed --only-binary :all:
    --disable-pip-version-check --no-input -- <name><spec>...` in an empty temporary directory.
    Only registry names are passed, never the user's requirement files (a `--no-binary` line in
    them would re-enable builds, RS13) and never direct references (pip builds those even with
    `--only-binary`, RS7, RS8).
  - npm and npx: `npm install --package-lock-only --ignore-scripts --no-audit --no-fund
    --allow-git=none --json -- <specs>` in a throwaway copy of the project's manifests
    (package.json, the lockfile, .npmrc and workspace members' package.json), read from the
    lockfile it writes. The user's tree is never touched. On Windows `npm.cmd` would pass the
    arguments through cmd.exe, so node runs npm's own `npm-cli.js` instead.
  - uv: `uv pip compile --no-build --no-header --no-annotate --no-config -` with the names on
    stdin, in an empty temporary directory. `uv add` and `uv lock` are never run, because they
    build the project itself (RS36).
  - yarn and pnpm: no resolver yet (no binary to verify against). Parse-only, with a notice
    (DEFERRED D20).
- **Sources.** Each tool's own configuration command reports a non-default index: `pip config
  list` and `npm config ls --json` (uv has none, RS34, so the fast parse's scan of its
  configuration files and environment stands). Download hosts other than the public ones in the
  resolver's output are reported too. Any non-default source is a finding that warns, and blocks
  with `--strict`. It also skips resolution: packages from another index may declare dependencies
  that pip would build (RS9).
- **Policy** (`resolver:` in the policy file, default `block` for both):
  - `on_transitive` is the strictest decision a dependency nobody named can get;
  - `on_unresolved` is the decision for a requirement the tool could not resolve without
    running package code: no wheel, a direct reference, a git dependency, or a tool error.

  A failure that no named requirement explains, such as a bare `npm install` with a git
  dependency, is reported against the project itself (`.`), so it never turns into a silent
  "clean". Findings of kind `unresolved` are SARIF rule SG006.
- **Fallback.** With no tool on PATH, no network, a timeout or `--offline`, the wrapper says
  "resolver mode skipped (reason); only the named packages were checked" and behaves as before.
  `--parse-only` opts out without a notice. A command the fast parse already stops (unknown,
  forbidden or unchecked parts) never reaches the resolver.
- **Scope.** `slopguard check` is unchanged: fast and offline-first, with no tool processes.
- **Process safety.** Resolvers run through a `ProcessRunner` port. Its subprocess adapter
  takes an absolute program and a list argv, never a shell. It refuses `.cmd` and `.bat` files,
  and enforces a timeout (180 s) and an output cap (32 MiB).
- **Known limits.**
  - Extras (`requests[socks]`) and environment markers are not passed to the resolver, so their
    extra dependencies are not resolved.
  - pip constraint files are not passed either, so the versions chosen may differ from the real
    install.
  - uv resolves for the default interpreter.
  - Latency (docs/performance.md) is 0.1 to 3 s per install command.

### Amendment 3 (bypass review round 1): npm

An adversarial review found npm inputs the wrapper read differently from npm. Each decision
below follows npm's own source (facts BN1-BN14 in docs/verification/resolvers.md):

- **Specs** are read as npm-package-arg reads them, deny by default: a registry package only for
  a semver range or a plain tag; git, URL, tarball and folder specs (`x@host.tld:u/r`,
  `x@vendor.tar`, `x@C:/dir`) are direct references; anything else is UNCHECKED (exit 3).
  package.json dependencies use the same reader.
- **Package sources** are one list shared by the `.npmrc` scan and the resolver's
  `npm config ls --json` check: registries, proxies, `noproxy`, `strict-ssl=false`, `ca`,
  `cafile`, `cert`, `key`, `userconfig`, `globalconfig`, `cache`, `offline`, `prefer-offline`
  (and `prefix` in a project `.npmrc`, which moves the global config file). `.npmrc` is read as
  ini 6 and @npmcli/config read it (CR-only lines, quoted keys, `${VAR}` in keys and values); a
  key still holding `${` is a source. In the resolver a value that differs from npm's default
  is a source.
- **The project** is npm's local prefix (or the workspace root above a member); every
  package.json below it is copied into the throwaway, whatever glob the workspaces use. npm
  runs there with a fresh `--cache` and `--prefer-online`; a cache miss (ENOTCACHED) is a
  failure, never "no network".
- **Local dependencies** (`file:`, `link:`, paths, tarballs) are unresolved, like pip's direct
  references, so `on_unresolved` blocks them by default; a lockfile link to a folder that was
  not copied fails closed.
- **Lockfile identity**: an entry whose registry tarball is not its own name and version is
  refused (resolver: unresolved; fast parse: UNCHECKED); another download host is a SOURCE
  finding in the fast parse too.

### Amendment 3, re-check (bypass review round 1): npm

An independent re-check of the npm fixes found variants still open. Decisions (facts BN15-BN20
in docs/verification/resolvers.md, BO1-BO2 in option-tables.md; regressions:
`tests/unit/test_bypass_round1b_npm.py`):

- **Lockfile sources.** A lockfile entry whose `resolved` is not on a registry host (a `file:`
  URL, a path, a tarball, git, GitHub shorthand, another host) is a direct reference: the
  resolver leaves it unresolved (DIRECT, blocked by default), the fast parse reports a
  `DirectReference` (UNCHECKED when the shape is not recognised; another web host stays a
  SOURCE finding). Links to copied workspace members stay allowed.
- **Workspace root.** From a member, the resolver asks npm (`npm prefix`) which root it would
  use; if that is not a folder above the member, or npm's configuration cannot be read there,
  everything is unresolved instead of skipping resolution.
- **The copy.** No walk without workspaces (root manifests plus local folder dependencies
  inside the project). With workspaces, node_modules and dot-folders no pattern names are
  skipped; `package.json` matches case-insensitively, and two names differing only in case
  fail closed.
- **Overrides.** `overrides` (nested too) go through the npm spec reader: local, git and URL
  sources are direct references, unreadable entries UNCHECKED.
- **Config size.** A config file over the 256 KiB read cap is UNCHECKED (exit 3), for every
  file read that way (`.npmrc`, `.yarnrc`, pip and uv files), never read in part.
- **Options.** `--strict-ssl` with value true (or none) is not a source change; only false
  is. npm and npx arguments are split as nopt splits them, so `--flag=value` on a Boolean flag
  makes `value` the next argument (`npm install --save=pkg` installs `pkg`, which is now
  checked).

### Amendment 3, continued (bypass review round 1): pip and uv

An adversarial review found inputs that the wrapper let through unchecked. The decisions for
the pip and uv half (facts: docs/verification/option-tables.md BR1-BR8, resolvers.md
RS41-RS43; regressions: `tests/unit/test_bypass_round1_pip.py`):

- **R1-r1-2, `-r` files by name.** Every file given with a requirements role (`pip -r`, `uv pip
  install -r`, `uv add -r`) is read as a pip requirements file whatever its name, so
  `-r yarn.lock` is no longer read as a yarn lockfile that yields nothing. uv reads some names
  in their own format (BR2): `pyproject.toml` keeps the pyproject parser, and other `.toml`,
  `.py`, `setup.cfg` and `environment.yml` files are unchecked. Choosing a parser by name stays
  for implicit project files only.
- **R1-r1-3, `pip --python`.** Forbidden (exit 3): pip would re-run under that interpreter and
  read its environment's own `pip.ini`. `PIP_PYTHON` and a `python` config key are unchecked.
  `uv pip install --python` is unchanged; nothing was found to show that uv reads per
  environment configuration, and this is recorded as an open point.
- **R1-r1-5 (pip half), proxy and TLS trust.** pip `--proxy`, `--cert`, `--client-cert` (and
  `--trusted-host`, already) and uv `--cert` change the package source: a warning, a block with
  `--strict`, and no resolution. `PIP_PROXY`, `PIP_CERT`, `PIP_CLIENT_CERT`, `PIP_TRUSTED_HOST`
  and the same keys in pip config files (or in `pip config list`) count too.
- **R1-r1-6, build constraints.** `--build-constraint` (uv `-b`) files are read like `-c`:
  they must exist, and option lines or direct references in them stop the install. A direct
  reference in a `-c` file now stops it too (pip downloads constraint links, BR6).
  `PIP_BUILD_CONSTRAINT`, a `build-constraint` config key, `UV_BUILD_CONSTRAINT` and
  `UV_CONSTRAINT` are unchecked.
- **R2-r1-1, specs dropped.** The resolver gets the requirements as written (pins, ranges,
  extras, markers), not the name-only keys used for assessment. Conflicting specs make the
  resolve fail, which leaves them unresolved (blocked by default). This lifts the amendment 2
  limit on extras and markers. `PackageRef` now carries `extras` and `marker`.
- **R2-r1-6, options dropped.** `InstallRequest` carries `resolver_options` (pip `--pre`,
  `--platform`, `--python-version`...; uv `--pre`, `--prerelease`, `--resolution`,
  `--exclude-newer`...) and the `-c` files, which the pip and uv resolvers pass on. This lifts
  the amendment 2 limit on constraint files. `--no-binary` with any value but `:none:` (and uv
  add's `--no-binary`, `--no-binary-package`, `PIP_NO_BINARY`, a `no-binary` config key) is
  unchecked, exit 3. This is the fail-closed choice: marking only the named packages unresolved
  would miss dependencies built under `:all:`. `--no-build-isolation` is left alone, because
  it fetches nothing more.
- **Known limits.** `uv add pkg>=2` against a project that pins `pkg<2` now fails to resolve
  and blocks, where uv would replace the pin (a false positive, fail-closed). The uv resolver
  still runs with `--no-config`, so `[tool.uv]` settings such as `override-dependencies`,
  `constraint-dependencies` or `no-binary` in a project are not seen by it.

### Amendment 3, re-check (bypass review round 1): pip and uv

An independent re-check of the fixes above found four variants still open. Decisions (facts:
option-tables.md BR9-BR14, resolvers.md RS44-RS46; regressions:
`tests/unit/test_bypass_round1b_pip.py`):

- **`-r x.pyw`.** uv reads `.pyw`, like `.py`, in any case, as a PEP 723 script; such a file is
  unchecked (exit 3) for uv and still a requirements file for pip. Every other suffix probed
  (`.pyi`, `.pyz`, `.ipynb`, `.cfg`, `.yaml`) is a requirements file for uv too.
- **uv configuration.** The resolver keeps `--no-config`; instead the config scan refuses
  (UNCHECKED, exit 3) every `uv.toml` / `[tool.uv]` setting, top level or `[pip]`, that changes
  what uv resolves, builds or fetches: forced builds, constraint, override, exclude and
  build-constraint lists, extra build dependencies, dependency metadata, `git`/`url`/`path`
  sources, the pre-release, resolution, exclude-newer, fork and index strategies, and `[pip]`
  `python-version`, `python-platform`, `group`. A value equal to uv's default is allowed.
  Proxies, `proxy-index`, `allow-insecure-host` and `torch-backend` are sources. Forwarding was
  rejected: it would have to copy uv's precedence between config files, and some settings have
  no safe resolver form. This lifts the `--no-config` limit noted above.
- **`UV_NO_BINARY`, `UV_NO_BINARY_PACKAGE`.** Unchecked, like `PIP_NO_BINARY`. The resolution
  variables `uv pip compile` reads itself (`UV_PRERELEASE`, `UV_RESOLUTION`, `UV_EXCLUDE_NEWER`...)
  reach the resolver through the inherited environment and stay allowed.
- **Direct references when resolution is skipped.** In resolver mode a direct reference is
  unresolved (blocked by default through `on_unresolved`) whether or not the resolver ran:
  a package source, `--offline`, no network, a missing tool or no resolver for the tool all
  leave it unresolved. `--parse-only` keeps it a warning (blocked with `--strict`). This applies
  to npm, pnpm and yarn too: the logic is in the application layer.
- **Known limits.** A `[tool.uv.sources]` entry with `workspace = true` stays allowed (the
  member is the project's own code), but the dependencies of workspace members are not read.
  uv reads only the nearest project configuration, while the scan reads every `uv.toml` and
  `pyproject.toml` up to the root, so a setting in an outer project can stop the install
  (fail-closed). `HTTP_PROXY`, `HTTPS_PROXY`, `SSL_CERT_FILE` and `UV_OFFLINE` / `offline`
  are not treated as sources for pip or uv.

### Amendment 3, second re-check (bypass review round 1)

A further independent re-check of the re-check fixes found five variants still open. The
decisions (facts BN21-BN22 in resolvers.md, BR15-BR17 in option-tables.md; regressions in
`tests/unit/test_bypass_round1c.py`):

- **npm lockfile `version` as the source.** Without `resolved`, npm installs `name@version`, so a
  `version` that is a path or git spec is where the entry comes from. The resolver now treats it
  like an off-registry `resolved`: unresolved, reason DIRECT. The fast parse already did.
- **Dot inside a workspace glob.** Any pattern segment that is a glob and holds a dot anywhere
  (`[.]hidden/*`) makes the walk enter every dot-folder. This fixes a regression of the re-check,
  which only looked for a dot at the start of a segment.
- **uv's other project or config file.** `UV_WORKING_DIR`, `UV_PROJECT`, `UV_CONFIG_FILE` and
  `--config-file` are unchecked (exit 3): the file or project uv would read is not the one the
  scan reads. `UV_CONFIG_FILE` and `--config-file` were source warnings, so a user who sets them
  globally now has to unset them for wrapped installs.
- **System uv config.** `$XDG_CONFIG_DIRS/uv/uv.toml` (default `/etc/xdg`) is scanned too.

### Amendment 4 (bypass review round 2): resolver fallback and npm's installed tree

Round 2 found two ways to make the resolver check less than the install fetches. Decisions
(facts RS47-RS49 and BN23-BN27 in docs/verification/resolvers.md, probes in
`fixtures/resolvers/bypass_round2_probes.txt`; regressions:
`tests/unit/test_bypass_round2_npm.py`):

- **R2-r2-1, a network word in a warning.** pip and uv repeat a requested extra's name in a
  warning, and npm repeats unknown `.npmrc` keys, on runs that succeed. A word such as
  `getaddrinfo` there used to turn a complete resolution into "no network". Three changes:
  - A run counts as offline only if it timed out or failed. A run that exited 0 with its whole
    output is always read.
  - The network test reads only the tool's own failure lines, anchored at the start of a line:
    - pip: urllib3's retry warning, or the OSError of a failed download;
    - uv: the `error:` / `cause:` transport lines;
    - npm: the `--json` error code, or failing that the `npm error code X` line.
    Echoed requirement text never starts a line. An HTTP 5xx from the index, and pip with
    `retries = 0`, now fail closed instead of falling back.
  - Under `--strict`, a resolution skipped for any reason other than `--offline` or
    `--parse-only` is an UNCHECKED issue, and the install stops (exit 3). The reasons include no
    network, a timeout, a missing tool and no resolver for yarn or pnpm. A skip caused by a
    package source still blocks with exit 1. Without `--strict` the fallback and its notice
    stay. This is in `application/install.py` (`strict`), called from `interfaces/cli.py`
    (`_resolve`) only when `--strict` is given.
- **R2-r2-2, npm and node_modules.** Without a lockfile it loads, npm builds on the installed
  node_modules tree and fetches the dependencies declared there. The resolver's throwaway copy
  never holds that tree. So when the install reads the project, npm would not build from a
  lockfile, and a node_modules folder npm reads holds a package, the resolver runs nothing and
  leaves everything unresolved (blocked by default). The reason given is "npm would build on
  the installed node_modules tree, which slopguard does not read; add a lockfile or remove
  node_modules".
  - "Would not build from a lockfile" means one of three things. There is no lockfile. The one
    npm reads (npm-shrinkwrap.json, else package-lock.json) does not parse as a JSON object.
    Or `package-lock` / `shrinkwrap` is off in npm's configuration or on the command line.
    `--package-lock`, `--no-package-lock`, `--shrinkwrap` and `--no-shrinkwrap` now have the
    role `resolution` in the npm option table, so the resolver sees them.
  - The node_modules folders checked are the root's, each workspace member's and each copied
    local folder's. An entry whose name starts with a dot (`.bin`, `.cache`, the hidden
    lockfile) does not count. The hidden lockfile alone changes nothing (BN25).
  - A loaded lockfile makes npm ignore the installed manifests (BN27), so it is trusted.
- **Known limits.**
  - A resolver timeout still falls back to the named packages without `--strict`. An install
    whose resolution is made slow on purpose is checked only by name.
  - `npm ci` with `package-lock=false` in npm's configuration and a non-empty node_modules now
    fails closed, although `npm ci` always reads the lockfile and deletes node_modules (a false
    positive). Global installs (`-g`) and `npx` do not copy the project, and are not checked
    against their installed trees.
  - With `package-lock=false` and no node_modules, the real install ignores the lockfile while
    the resolver (`--package-lock-only`) reads it, so the two can pick different versions.

### Amendment 4, continued (bypass review round 2): pip and uv, the installed environment

pip and `uv pip install` keep an installed distribution that satisfies a requirement and follow
the Requires-Dist of its installed METADATA. The resolvers resolved from registry metadata
only (pip `--ignore-installed`, `uv pip compile` in an empty directory), so a dependency
planted in a dist-info of the project's `.venv` was installed unchecked (finding R2-r2-3).
Decisions (facts RS50-RS57 in docs/verification/resolvers.md; regressions:
`tests/unit/test_bypass_round2_pip.py`):

- **Same program, same place.** Every resolver step runs the program the real command runs
  (`pip3`, `python -m pip` or a path, found with `which` as the wrapper finds it), not
  whatever `pip` is first on PATH. After a successful resolve, each Python resolver looks at
  the environment that program installs into, in the directory where the command runs.
- **uv.** The same requirements, resolution options and constraint files go to
  `uv pip install --dry-run --no-build --no-require-hashes`, with the command's environment
  options (`--python`, `--system`, `--target`, `--prefix`, `--user`,
  `--break-system-packages`, interpreter discovery) and the project's uv configuration, which
  can also pick the environment. uv refuses a direct URL in a dependency's metadata and builds
  nothing. Every package it would install is checked; output that uv's own count does not
  confirm fails closed. `uv add` is unchanged: `uv lock` ignores installed metadata.
- **pip.** `pip show` was the first choice but prints only requirement names: it hides extras,
  version pins and direct URLs, and a `quiet` setting empties it. A second dry run without
  `--ignore-installed` would build a direct URL named in installed metadata. So the resolver
  reads `pip inspect` (read-only, offline: every installed distribution with its raw
  requirements and the environment's marker values) and walks the installed requirements
  reachable from the resolved packages with pip's rules: markers, extras, and an installed
  version kept when the specifier contains it. Installed packages kept that way are checked.
  A direct URL, a requirement only a version the resolve did not choose satisfies, extras on a
  package that is not kept, or an unreadable requirement is unresolved, so `on_unresolved`
  (block by default) decides; the name is checked as well.
- **Fail closed.** A failed, timed-out, truncated or unreadable `pip inspect` or uv dry run,
  or a walk over 4096 steps, leaves every requirement unresolved. A network failure during
  the uv dry run skips resolution with the usual notice.
- **Known limits.**
  - The pip walk follows pip's rules, but it is not pip's resolver. It assumes pip keeps every
    installed version that satisfies a requirement, and that pip picks the resolved version
    when that one satisfies. Both choices check more, not less.
  - Latency: uv now resolves twice and pip starts a third time for `pip inspect` (measured: uv
    81 to 152 ms, pip 2.6 to 4.6 s, docs/performance.md). `uv pip install` without any
    environment is blocked as unresolved, where uv itself would fail with "No virtual
    environment found". The dry run creates uv's empty `.venv/.lock`.
  - `pip inspect` starts the target interpreter, so `.pth` files in that environment run, as
    they do for the real command and the earlier resolver steps. With `python -m pip` the
    command's directory is on `sys.path`, so pip counts a dist-info there as installed; the
    inspection runs there for that reason.
  - Resolution skipped (`--offline`, no network, a package source) still checks only the
    named packages, as before (amendment 2).

### Amendment 5 (R1 conformance check)

A read-only conformance check of the option tables against npm 11.9.0, pip 26.3.1 and uv
0.13.16 found eight places where slopguard read argv unlike the tool; all were re-verified
(facts R1C1-R1C11 in option-tables.md; regressions in `tests/unit/test_r1_conformance.py`).

- **npx is modelled, not approximated.** npx arguments are rewritten exactly as
  `bin/npx-cli.js` does (shorthands, `-p`, `--shell`, `--no-install`, the `--` it inserts) and
  then read with the `npm exec` table, so the package checked is the first positional nopt sees.
  The options npx removed (`-n`, `--npm`, `--node-arg` and the removed switches) are forbidden:
  npx drops them with the word after them.
- **nopt's word taking, precisely.** A flag whose type list has `Boolean`, and every
  `--no-<key>` whose key has a type list, takes the words nopt gives it (`true`/`false`, the
  list's words, `null`, a number, or any word not starting `-x` when the list has `String`).
  This fits the engine as two spec fields and one predicate (`takes_word`), which also decides
  how `--name=value` is split. The table is checked against the config-definitions fixture, so
  the fallback (refusing `--browser` and every `--no-<key>` followed by a word) was not needed.
  `--no-node-options`, `--no-package` and `--no-local-address` are forbidden, and
  `--no-workspace` selects a workspace.
- **`String` options** (`--pack-destination`, `--scope`, `--call`) leave a following option
  alone, also in the `--name=-x` form (`--tag=--registry=URL` is a source).
- **Resolution options.** npm `--tag` and `--before` and pip `--use-deprecated` go to the
  resolver. npm `--package-lock=false` (any spelling) makes the resolver work without the
  copied lockfiles, which is what the real install reads; contradicting settings stop the
  install. uv add `--extra X` becomes part of each requirement named on the command line; with
  `-r` files too it stops the install, because those are read without the extra.
- **Smaller fixes.** Options before the npm verb are read with the right syntax
  (`dataclasses.replace`), and pip 26.3.1's hidden `--only-dependencies` is known.

## Consequences

- A blocked install leaves nothing installed and explains why on stderr.
- SARIF fingerprints (`slopguardFinding/v1`) are stable across runs, so code scanning tracks
  alerts instead of reopening them.
- The pre-commit hook needs slopguard on PATH; this is documented in the README.
- Live behaviour of the action on GitHub is not tested here (no credentials or runner): see
  DEFERRED.md.
