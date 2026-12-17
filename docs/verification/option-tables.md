# Verification: installer option tables and real option-parser behaviour (R1)

- Checked on: 2026-12-17 (local date; HTTP fetches 2026-12-17 ~03:36-03:42 UTC).
- Tools run locally (Windows 11, Git Bash): **pip 25.3** (Python 3.14, `C:\Python314`), **uv 0.13.16** (`8787597ab 2026-12-15 x86_64-pc-windows-msvc`), **npm 11.9.0** (node v24.14.0; bundled nopt 9.0.0, @npmcli/config 10.6.0).
- **yarn and pnpm are not installed.** Everything about them comes from the official docs pages and is UNVERIFIED until a binary is run.
- Method:
  - Verbatim `--help` captures.
  - Parser probes with network effects disabled: pip `--no-index --dry-run`; uv `--offline` (plus `--dry-run` where it exists) in a scratch directory with a scratch venv and cache; npm `config get` (read-only), or `install --dry-run --ignore-scripts --offline` with an empty scratch cache and an empty scratch `--userconfig`.
  - Read-only introspection of the installed parsers: pip's optparse objects and npm's config definitions.
  - Source reading of the installed files (pip, optparse, nopt, @npmcli/config, npx-cli.js) and of uv's CLI source at tag `0.13.16`.
- Every probe used the fake name `zz-slopguard-probe-404` and reserved `.invalid` hosts. Nothing was installed, published or logged in to. The npm `package.json` and the uv `pyproject.toml` were byte-identical after the probes (checked with `diff`).
- Personal data: user names in paths were replaced by `<user>`, and this host's IP addresses were removed from the npm definitions dump (`local-address` enum).
- Adversarial verification (2026-12-17, ~03:50-04:00 UTC): every VERIFIED claim was checked against its fixture, and the cheap probes were re-run in new scratch directories outside the repository. Those re-runs were pip `--no-index --dry-run`, uv `--offline`, npm `config get` and `--help` exit codes. The verifier also re-fetched uv `lib.rs` at tag 0.13.16 (200, same ETag), https://pip.pypa.io/en/stable/topics/configuration/ (200, v26.3.1, same Last-Modified) and https://pnpm.io/cli/dlx (308, `Location: /cli/pnx`). The checks led to corrections in OT12 (`--isolated` still loads `PIP_CONFIG_FILE`), OT21 (uv has other subcommand aliases), OT29 (`color` does not consume arbitrary words) and OT33 (npx value options consume dash-led arguments). Re-check output is appended to the pip, uv and npm probe fixtures under "Adversarial re-check" headings. No signed URLs, e-mail addresses or host IPs were found in the fixtures. The only addresses are the example git URLs in npm's own docs.

## Sources

- Local tools (versions above). Installed files read:
  - `C:/Python314/Lib/site-packages/pip/_internal/cli/parser.py`, `.../cli/cmdoptions.py`, `.../commands/install.py`, `.../configuration.py`, `.../cli/status_codes.py`
  - `C:/Python314/Lib/optparse.py`
  - `C:/Program Files/nodejs/node_modules/npm/node_modules/nopt/lib/nopt-lib.js`
  - `.../npm/node_modules/@npmcli/config/lib/index.js`, `.../lib/definitions/index.js`, `.../lib/type-defs.js`
  - `.../npm/bin/npx-cli.js`
  - npm's bundled docs `.../npm/docs/content/commands/{npm-install,npm-ci,npm-exec,npx}.md` and `.../using-npm/config.md`
- pip configuration docs: https://pip.pypa.io/en/stable/topics/configuration/. The page title is "pip documentation **v26.3.1**"; the local pip is 25.3. Response: 200, `Last-Modified: Thu, 10 Dec 2026 09:20:33 GMT`.
- uv CLI source at the installed tag: https://raw.githubusercontent.com/astral-sh/uv/0.13.16/crates/uv-cli/src/lib.rs (200, 296229 bytes, ETag `c23aad94...e990a`) and `.../compat.rs` (200, ETag `aee0845c...41b98`).
- Yarn Classic: https://classic.yarnpkg.com/en/docs/cli/add, `/install`, `/global` (each 200).
- Yarn Berry: https://yarnpkg.com/cli/add, `/cli/install`, `/cli/dlx` (each 200; Docusaurus `docusaurus_version=current`).
- pnpm: https://pnpm.io/cli/add (200), https://pnpm.io/cli/install (200), https://pnpm.io/cli/dlx (**308 Permanent Redirect, `Location: /cli/pnx`**). https://pnpm.io/cli/pnx returned 200; the page title is "pnx" with "Aliases: pnpm dlx, pnpx". These are pnpm **v12.x** docs (the pages cite "Added in: v12.25.0").

## Fixtures (`fixtures/option-tables/`)

| File | What |
|---|---|
| `pip-25.3_pip--help.txt`, `pip-25.3_pip-install--help.txt` | verbatim help + exit code |
| `pip-25.3_install_parser_options.json` | every option string pip 25.3's own parser registers for `install` (+ main parser), incl. aliases/hidden; `takes_value`, `action`, `metavar` |
| `pip-26.3.1_install_parser_options.json` | the same for pip 26.3.1 (R1 conformance check, R1C10): adds `--only-dependencies` (hidden alias of `--only-deps`) |
| `pip-25.3_parser-probes.txt` | abbreviation / ambiguity / unknown option / short-option combining / index-option prefix probes |
| `pip-25.3_config-env-probes.txt` | `pip config list`, `pip config debug`, `PIP_*` env mapping probes |
| `pip-25.3_optparse-config-source-excerpts.txt` | line-numbered excerpts: optparse matching, pip parser/config code, status codes |
| `pip-docs_stable_topics-configuration_excerpt.txt` | pip docs (v26.3.1) configuration page text: file locations, env vars, precedence |
| `uv-0.13.16_uv--help.txt`, `..._uv-pip--help.txt`, `..._uv-pip-install--help.txt`, `..._uv-add--help.txt`, `..._uv-pip-compile--help.txt`, `..._uv-lock--help.txt` | verbatim help + exit code |
| `uv-0.13.16_parser-probes.txt` | clap probes (abbreviation, unknown, hidden aliases, `=`/attached values, `-qq`, subcommand prefixes) |
| `uv-0.13.16_cli-source-options.json`, `uv-0.13.16_cli-source-excerpts.txt` | option/alias/hidden table derived from uv-cli source at tag 0.13.16 + verbatim excerpts |
| `npm-11.9.0_npm--help.txt`, `..._npm-install--help.txt`, `..._npm-ci--help.txt`, `..._npm-exec--help.txt`, `..._npm-config--help.txt` | verbatim help + exit code |
| `npm-11.9.0_docs_npm-install.md`, `..._docs_npm-ci.md`, `..._docs_npm-exec.md`, `..._docs_npx.md`, `..._docs_config.md` | npm's own bundled docs (copied unchanged) |
| `npm-11.9.0_config-definitions.json` | all 170 config keys with nopt type, shorthand, deprecated flag; 40 shorthands |
| `npm-11.9.0_parser-probes.txt` | nopt probes (abbrev, ambiguity, unknown, single-dash long, `--no-`, bool `false` consumption, `-gD`, env vars, project `.npmrc`, scoped registry key) |
| `npm-11.9.0_nopt-config-source-excerpts.txt`, `npm-11.9.0_bin_npx-cli.js.txt` | line-numbered source |
| `yarn-classic-docs_cli-{add,install,global}.txt`, `yarn-berry-docs_cli-{add,install,dlx}.txt`, `pnpm-docs_cli-{add,install,dlx-pnx}.txt` | docs pages as text (HTML stripped), with fetch headers |

## Observations

### pip 25.3 (optparse)

Source: `pip-25.3_parser-probes.txt`. All runs used `--no-index --dry-run`.

| Command (`pip install --no-index --dry-run ...` unless shown) | stderr (excerpt) | exit |
|---|---|---|
| `pip install --no-ind --dry-ru zz-slopguard-probe-404` | `ERROR: Could not find a version that satisfies the requirement zz-slopguard-probe-404 (from versions: none)` (identical to the unabbreviated run) | 1 |
| `--no-c zz-...` | usage block, then `ambiguous option: --no-c (--no-cache-dir, --no-clean, --no-color, --no-compile?)` | **2** |
| `--req reqs.txt` | `ambiguous option: --req (--require-hashes, --require-venv, --require-virtualenv, --requirement?)` | 2 |
| `--zz-nope zz-...` | usage block, then `no such option: --zz-nope` | **2** |
| `-vv --extra-ind=https://example.invalid/simple zz-...` | stdout `Ignoring indexes: https://pypi.org/simple,https://example.invalid/simple` | 1 |
| `-vv --extra-ind https://example.invalid/simple` (space) | same `Ignoring indexes: ...,https://example.invalid/simple` | 1 |
| `-vv --index-u=...`, `-vv --ind=...`, `-vv -ihttps://example.invalid/simple`, `-vv --pypi=...` | `Ignoring indexes: https://example.invalid/simple` (the URL replaced the default index) | 1 |
| `-vv --find=https://example.invalid/links` | `Looking in links: https://example.invalid/links`, then 5 `WARNING: Retrying ... getaddrinfo failed` (pip tried to resolve the reserved `.invalid` host; `--no-index` does not disable `--find-links`) | 1 |
| `-qqr reqs.txt` | only the two ERROR lines (the `Defaulting to user installation` stdout line is suppressed, so `-qq` counted) | 1 |
| `-rreqs.txt` | the ERROR lines for `zz-slopguard-probe-404` (file read) | 1 |
| `-r=reqs.txt` | `ERROR: Could not open requirements file: [Errno 2] No such file or directory: '=reqs.txt'` | 1 |
| `--requirement=reqs.txt` | file read | 1 |
| `pip inst ...` | `ERROR: unknown command "inst" - maybe you meant "list"` | 1 |
| `pip --isol install ...` | accepted (general option, abbreviated, before the command) | 1 |
| `pip --no-index install ...` | `no such option: --no-index` (install options are not accepted before the command) | 2 |

Source facts (`pip-25.3_optparse-config-source-excerpts.txt`):
- `optparse.py:1448-1455`: `_match_long_opt` returns `_match_abbrev(opt, self._long_opt)`. Lines 1642-1662 of `_match_abbrev`: an exact match wins; otherwise a **unique prefix** is accepted, none raises `BadOptionError`, and several raise `AmbiguousOptionError`. The messages are at lines 134 and 145-146.
- `optparse.py:1457-1491` (`_process_long_opt`): `--opt=value` splits at the first `=`. Lines 1493-1530 (`_process_short_opts`): short flags are processed one character at a time. The first flag that takes a value consumes the rest of the token (`-rFILE`, and `-r=FILE` gives the value `=FILE`) or, failing that, the next argument.
- pip does not disable this. `grep -rn "abbrev\|_match_long_opt" pip/_internal` finds only an unrelated comment (`vcs/git.py:203`). `ConfigOptionParser.error` (`parser.py:296-298`) prints the usage and exits with `UNKNOWN_ERROR`, which is `2` (`status_codes.py:3`).
- `parser.py:45-49`: the help formatter prints only `option._short_opts[0]` and `option._long_opts[0]`. Introspecting the parser (`pip-25.3_install_parser_options.json`) shows these extra spellings: `--pypi-url` (= `-i/--index-url`), `--no-dependencies`, `--source`, `--source-dir`, `--source-directory`, `--require-venv`, `--log-file`, `--local-log` and `--default-timeout`. It also shows options hidden with `SUPPRESS_HELP`: `--no-user`, `--use-pep517` and `--no-python-version-warning`. The prefix `--pypi` resolved to `--index-url` in the probe.

### pip environment variables and config files

Sources: `pip-25.3_config-env-probes.txt` and `pip-docs_stable_topics-configuration_excerpt.txt`.

- Docs: "Pip's command line options can be set with environment variables using the format `PIP_<UPPER_LONG_NAME>`. Dashes (`-`) have to be replaced with underscores (`_`)."
  - A repeatable option takes a space-separated list, e.g. `PIP_FIND_LINKS="http://mirror1... http://mirror2..."`. A count option takes a number (`PIP_VERBOSE=3`).
  - Precedence: "Command line options override environment variables, which override the values in a configuration file", and a `[<command>]` section overrides `[global]`.
- Code: `configuration.py:331-337` yields every `PIP_*` variable (except `PIP_VERSION` and `PIP_HELP`, line 36) as the lower-cased name. `_normalize_name` (lines 53-57) maps `_` to `-`. `parser.py:221` looks up `self.get_option("--" + key)`, and `optparse.py:1021-1023` does an **exact** dict lookup. Environment and config keys are therefore **not** prefix-matched, but every long alias works.
- Probes (all with `--no-index --dry-run`):
  - `PIP_INDEX_URL=https://example.invalid/simple` gave `Ignoring indexes: https://example.invalid/simple`.
  - `PIP_PYPI_URL=...` (hidden alias) worked the same way.
  - `PIP_EXTRA_IND=...` was **ignored** (`Ignoring indexes: https://pypi.org/simple`).
  - `PIP_FIND_LINKS=./zz-local-links-dir` gave `Looking in links: ./zz-local-links-dir`.
  - `PIP_EDITABLE=./zz-nonexistent-dir` with a bare `pip install --no-index --dry-run` gave `ERROR: ./zz-nonexistent-dir is not a valid editable requirement...`.
  - **`PIP_REQUIREMENT=reqs.txt` with a bare `pip install --no-index --dry-run` resolved `zz-slopguard-probe-404` from the file.** The same with `--isolated` gave `ERROR: You must give at least one requirement to install`, exit 1.
  - `PIP_NO_INDEX=1` with no `--no-index` on the command line also gave `Ignoring indexes: ...`.
  - **`--isolated` does not ignore `PIP_CONFIG_FILE`** (verifier re-check). With `PIP_CONFIG_FILE` pointing at a scratch file that sets `index-url = https://example.invalid/from-pip-config-file`, `pip install --no-index --dry-run -vv --isolated ...` still printed `Ignoring indexes: https://example.invalid/from-pip-config-file`, and `pip --isolated config debug` listed the file under `env:`. In the source, `configuration.py:124-128` skips only `_load_environment_vars()` when isolated, while `iter_config_files` (lines 351-370) still yields the `PIP_CONFIG_FILE` file, which it reads straight from `os.environ`. The env-labelled re-runs of the probes above are appended to `pip-25.3_config-env-probes.txt`.
- `pip config list` printed nothing with no config files present. With variables set it printed `:env:.index-url='https://example.invalid/simple'` and `:env:.zz-slopguard-probe='1'`: one `<variant>.<key>='<value>'` line each, unknown keys included.
- `pip config debug` prints the sections `env_var:`, `env:`, `global:`, `site:` and `user:`, one `<path>, exists: <bool>` line per file and `KEY='value'` lines for environment variables. Paths on this Windows host:
  - global `C:\ProgramData\pip\pip.ini`
  - site `C:\Python314\pip.ini`
  - user `C:\Users\<user>\pip\pip.ini` (legacy) and `C:\Users\<user>\AppData\Roaming\pip\pip.ini`
- Docs locations:
  - **Unix**: global `$XDG_CONFIG_DIRS/pip/pip.conf` and `/etc/pip.conf`; user `$HOME/.config/pip/pip.conf` (respects `XDG_CONFIG_HOME`) plus legacy `$HOME/.pip/pip.conf`; site `$VIRTUAL_ENV/pip.conf` or the Python installation root.
  - **macOS**: global under `XDG_DATA_DIRS`, else `/Library/Application Support/pip/pip.conf`; user `$XDG_DATA_HOME/pip/pip.conf`, `$HOME/Library/Application Support/pip/pip.conf` or `$HOME/.config/pip/pip.conf` (in that order of preference); plus legacy `$HOME/.pip/pip.conf`. The XDG handling is "Changed in version 26.2", so it is **not** in the local 25.3.
  - **Windows**: global `C:\ProgramData\pip\pip.ini`; user `%APPDATA%\pip\pip.ini` plus legacy `%HOME%\pip\pip.ini`; site `%VIRTUAL_ENV%\pip.ini`.
  - `PIP_CONFIG_FILE` is loaded last; `os.devnull` disables all files. If the file exists, the user config is skipped (`configuration.py:351-359`).

### uv 0.13.16 (clap)

Source: `uv-0.13.16_parser-probes.txt`. All runs used `--offline` in a scratch dir with a scratch `.venv` and `UV_CACHE_DIR`.

| Command | stderr (excerpt) | exit |
|---|---|---|
| `uv pip install --offline --dry-run zz-slopguard-probe-404` | `error: No solution found when resolving dependencies` / `cause: Because zz-slopguard-probe-404 was not found in the cache ...` / `hint: Packages were unavailable because the network was disabled...` | 1 |
| `uv pip install --offline --dry-ru zz-...` | `error: unexpected argument '--dry-ru' found` / `tip: a similar argument exists: '--dry-run'` / `Usage: ...` / `For more information, try '--help'.` | **2** |
| `uv pip install --offl --dry-run zz-...` | `error: unexpected argument '--offl' found` / `tip: a similar argument exists: '--offline'` | 2 |
| `uv pip install ... --zz-nope zz-...` | `error: unexpected argument '--zz-nope' found` / `tip: to pass '--zz-nope' as a value, use '-- --zz-nope'` | **2** |
| `uv pip install ... --requirement reqs.txt` / `--requirement=reqs.txt` / `--requirements=reqs.txt` / `-rreqs.txt` / **`-r=reqs.txt`** | resolution error naming `zz-slopguard-probe-404` (the file was read in every form; unlike pip, `-r=FILE` drops the `=`) | 1 |
| `uv pip install ... -qq zz-...` / `-qqr reqs.txt` | (no output) | 1 |
| `uv pip install ... --index-url=https://example.invalid/simple zz-...` | resolution error (accepted) | 1 |
| `uv pip install ... --constraint reqs.txt` / `--override reqs.txt` / `--build-constraint reqs.txt` | accepted (resolution error) | 1 |
| `uv add --offline --no-sync --requirement reqs.txt` / `--requirements=reqs.txt` / `-rreqs.txt` / `--constraint reqs.txt zz-...` | `error: Failed to add dependencies` ... (accepted) | 1 |
| `uv add --offline --no-sync --dry-run zz-...` | `error: unexpected argument '--dry-run' found` (**`uv add` has no `--dry-run`**) | 2 |
| `uv add --offline --no-sy zz-...` | `unexpected argument '--no-sy' found` / `tip: a similar argument exists: '--no-sync'` | 2 |
| `uv pip inst ...`, `uv pip i ...` | `error: unrecognized subcommand 'inst'` / `tip: some similar subcommands exist: ...` | 2 |
| `uv pip compile --offline --requirement reqs.txt` | `error: unexpected argument '--requirement' found` (compile takes files as positionals `[SRC_FILE]...`) | 2 |
| `uv lock --offline --dry-run` | `Resolved 1 package in 3ms` / `Add probe v0.1.0` | 0 |

Source (`uv-0.13.16_cli-source-excerpts.txt`, `uv-0.13.16_cli-source-options.json`):
- `lib.rs:1960` and `lib.rs:3833`: `alias = "requirement"` on `-r/--requirements` (pip install, add).
- `lib.rs:1335/1351/1365/1379`: `constraint`, `override`, `exclude` and `build-constraint` on the plural forms. `lib.rs:3849`: `constraint` for `uv add`.
- `lib.rs:262`: `--allow-insecure-host` has the alias `trusted-host`.
- Other aliases found: `--force-reinstall`, `--compile`, `--no-compile`, `--config-settings`, `--raw-sources`, `--unsafe-package`, `--no-exact` and `--preview-feature`.
- `compat.rs:345-370`: `--user` is visible but rejected with "pip's `--user` is unsupported (use a virtual environment instead)". `--disable-pip-version-check` is hidden and only warns.
- clap aliases are not shown in `--help`.
- The source table comes from a regex scan, not a Rust parser. Cross-checked against `--help`, every visible help option was found except the cache options (`-n/--no-cache`, `--cache-dir`, defined in the `uv-cache` crate), `--cert`, `--config-file` and `--no-config`. The tables below take those from `--help`.

### npm 11.9.0 (nopt 9.0.0 via @npmcli/config 10.6.0)

Source: `npm-11.9.0_parser-probes.txt`. `npm config get` is read-only, and `--userconfig` pointed at an empty scratch file.

| Command | stdout / stderr (excerpt) | exit |
|---|---|---|
| `npm config get dry-run ignore-scripts --dry --ignore-scr` | `dry-run=true` `ignore-scripts=true`; stderr `npm warn Expanding --dry to --dry-run. This will stop working in the next major version of npm.` (same for `--ignore-scr`) | 0 |
| `npm install --dry --ignore-scr --offline ... zz-slopguard-probe-404` | the same two `Expanding` warnings, then `npm error code ENOTCACHED` / `npm error request to https://registry.npmjs.org/zz-slopguard-probe-404 failed: cache mode is 'only-if-cached' but no cached response is available.` | 1 |
| `npm config get zz-nope --zz-nope` | `true`; `npm warn Unknown cli config "--zz-nope". This will stop working in the next major version of npm.` | 0 |
| `npm config get zz-nope --zz-nope somevalue` | `zz-nope=true` `somevalue=undefined`; `npm warn "somevalue" is being parsed as a normal command line argument.` + the Unknown warning | 0 |
| `npm install ... --zz-nope zz-slopguard-probe-404` | the `"zz-slopguard-probe-404" is being parsed as a normal command line argument.` and Unknown warnings, then **install continued** (ENOTCACHED for that package) | 1 |
| `npm config get registry --re https://example.invalid/` | `registry=https://registry.npmjs.org/` `https://example.invalid/=undefined`; `npm warn Unknown cli config "--re".` (ambiguous prefix: not expanded, not an error) | 0 |
| `npm install ... --re https://example.invalid/ zz-...` | `npm error request to https://example.invalid/ failed` (**the URL became a package spec**) | 1 |
| `npm config get fund audit --no-fund --no-aud` | `fund=false` `audit=true`; `npm warn Unknown cli config "--aud"` (`aud` is ambiguous: `audit`, `audit-level`) | 0 |
| `npm config get registry -registry=https://example.invalid/` | `https://example.invalid/` (single-dash long form accepted, no warning) | 0 |
| `npm install ... -registry=https://example.invalid/ zz-...` | `npm error request to https://example.invalid/zz-slopguard-probe-404 failed` | 1 |
| `npm config get registry --reg https://example.invalid/` | `https://example.invalid/` (`reg` is a declared shorthand: no warning) | 0 |
| `npm config get update-notifier --no-update-notifier` | `false` (`--no-` works for keys not listed in help) | 0 |
| `npm config get dry-run --dry-run false` / `save-dev --save-dev false` | `false` (a Boolean option **consumes** a following `true`/`false`) | 0 |
| `npm config get global save-exact save-dev -gED` | all `true` (combined single-char shorthands) | 0 |
| `npm config get prefix -C C:/zz-slopguard-prefix` | `C:\zz-slopguard-prefix` | 0 |
| `npm config get call -c "echo hi"` | `echo hi` | 0 |
| `npm config get @zzscope:registry --@zzscope:registry=https://example.invalid/scoped/` | `https://example.invalid/scoped/` (no warning) | 0 |
| `npm config get script-shell --shell=zz-shell` | `null` (`--shell` is npm's `shell` key, for `npm explore`) | 0 |
| env `npm_config_registry=https://example.invalid/env/` | `https://example.invalid/env/` | 0 |
| env `npm_config_zz_nope=1` | `1`; `npm warn Unknown env config "zz-nope".` | 0 |
| project `.npmrc` `registry=https://example.invalid/project/` | `https://example.invalid/project/`; with `--registry=https://example.invalid/cli/` also given: `https://example.invalid/cli/` | 0 |
| `npm install --dry-run --ignore-scripts --offline` (no args) | `up to date in 1s` | 0 |
| `npm --help` | usage text | **1** (`npm <cmd> --help` exits 0) |

Source (`npm-11.9.0_nopt-config-source-excerpts.txt`):
- `nopt-lib.js:264`: `const abbrevs = abbrev(Object.keys(types))`. Lines 307-315: when `abbrevs[arg] !== arg`, `abbrevHandler(arg, abbrevs[arg])` is called and the name is expanded. npm sets `nopt.abbrevHandler = this.abbrevHandler` (`@npmcli/config/lib/index.js:373`), which only warns (`index.js:542-544`). An ambiguous prefix has no `abbrevs` entry, so it falls to the unknown-key path (lines 346-361), which treats it as a Boolean.
- `nopt-lib.js:300` and `resolveShort` line 460: `arg.replace(/^-+/, '')` strips **any number of leading dashes**, so `-registry` = `--registry`. Lines 477-481 expand a token made only of single-char shorthands (`-gED`).
- `nopt-lib.js:302-305`: `--no-` prefixes toggle negation for any key. Lines 363-372: Boolean options consume a following `true`/`false`. Lines 377-396: for mixed types, a following token is consumed only if it is one of the type's literal values, `null` (when the type allows null), a number (Number types), or any word not starting with a single dash when the type includes `String`. Probes (verifier, appended to `npm-11.9.0_parser-probes.txt`): `browser` (`null / Boolean / String`) consumed `zzval`. `color` (`always / Boolean`) consumed `always` and `false` but **not** `zzval`, which stayed a positional. `yes` (`null / Boolean`) consumed `null` but not `zzval`.
- `@npmcli/config/lib/index.js:351`: `/^npm_config_/i` (case-insensitive) and `_` -> `-` (line 355). Lines 611-624: unknown keys only warn ("This will stop working in the next major version of npm.").
- `npm-11.9.0_bin_npx-cli.js.txt` (installed `bin/npx-cli.js`), lines 66-123: npx pre-scans argv up to the first positional and inserts `--` before it.
  - `-p` becomes `--package` (lines 74-76), `--shell` becomes `--script-shell` (78-79), `--no-install` becomes `--yes=false` (82-83).
  - Any option that is not a known switch **consumes the next argument if that does not start with `-`** (108-117). The value options listed at lines 47-59 (`package`/`p`, `cache`, `userconfig`, `call`/`c`, `shell`, plus the removed `npm`, `node-arg`, `n`) consume the next argument **even if it starts with `-`** (line 109, `opts.has(key) ||`). An `=` form (`--opt=v`) consumes nothing further.
  - In `npm exec`, `-p` is `--parseable`, not `--package` (shorthands in `npm-11.9.0_config-definitions.json`).
  - This npx behaviour was read from source only. npx was not run, because it would fetch.

## Claims

| ID | Claim | Verdict | Notes |
|---|---|---|---|
| OT1 | pip 25.3 accepts unambiguous long-option prefixes (`--no-ind --dry-ru` = `--no-index --dry-run`) | **VERIFIED** | probe; output identical to unabbreviated run |
| OT2 | pip ambiguous prefix fails with `ambiguous option: --no-c (--no-cache-dir, --no-clean, --no-color, --no-compile?)` after a usage block on stderr, exit 2 | **VERIFIED** | probe; `UNKNOWN_ERROR = 2` (`status_codes.py:3`) |
| OT3 | pip unknown option: `no such option: --zz-nope`, exit 2 | **VERIFIED** | probe |
| OT4 | pip reads `--extra-ind=URL` as `--extra-index-url`; `--ind`/`--index-u`/`--pypi` as `--index-url`; `--find` as `--find-links` | **VERIFIED** | `-vv` "Ignoring indexes"/"Looking in links" lines. `--find-links` is honoured even with `--no-index` (pip attempted DNS for `example.invalid`) |
| OT5 | pip does not disable optparse abbreviation | **VERIFIED** | `optparse.py:1448-1455`, `1642-1662`; no override in `pip/_internal` (grep) |
| OT6 | pip short options combine: `-qqr FILE` and `-rFILE` work; `-r=FILE` reads a file literally named `=FILE` | **VERIFIED** | probe; `optparse.py:1493-1530` |
| OT7 | pip `--help` hides alias spellings and some options; accepted extras include `--pypi-url`, `--no-dependencies`, `--source[-dir\|-directory]`, `--require-venv`, `--log-file`, `--local-log`, `--default-timeout`, hidden `--no-user`, `--use-pep517`, `--no-python-version-warning` | **VERIFIED** | parser introspection; `parser.py:45-49`; `--pypi` probe |
| OT8 | pip command options are rejected before the command name (`pip --no-index install` gives `no such option`, exit 2); general options are accepted (and abbreviated) there | **VERIFIED** | probe |
| OT9 | pip subcommands are not prefix-matched (`pip inst` gives `ERROR: unknown command "inst" - maybe you meant "list"`, exit 1) | **VERIFIED** | probe |
| OT10 | Every pip long option can come from `PIP_<UPPER_LONG_NAME>` (dashes to underscores), including name sources: `PIP_REQUIREMENT`, `PIP_EDITABLE`, `PIP_FIND_LINKS`, `PIP_INDEX_URL`, hidden alias `PIP_PYPI_URL`; a bare `pip install` with `PIP_REQUIREMENT` set installs from that file | **VERIFIED** | docs (v26.3.1) + 25.3 probes + `configuration.py:331-337`, `parser.py:221` |
| OT11 | pip env/config keys are exact names (not prefix-matched): `PIP_EXTRA_IND` is ignored | **VERIFIED** | probe; `optparse.py:1021-1023` exact lookup |
| OT12 | `--isolated` makes pip ignore `PIP_<OPTION>` env vars and the user config file. It does **not** ignore `PIP_CONFIG_FILE`, global or site config | **VERIFIED** | help text; probes: `PIP_INDEX_URL` and `PIP_REQUIREMENT` were ignored with `--isolated`. Verifier correction: `PIP_CONFIG_FILE` is still loaded under `--isolated` (probe + `configuration.py:124-128, 351-370`), so adding `--isolated` does not neutralise every env-based source |
| OT13 | Precedence CLI > env > config file; `[<command>]` section > `[global]`; `PIP_CONFIG_FILE` loaded last, `os.devnull` disables files, an existing `PIP_CONFIG_FILE` skips the user file | **VERIFIED** | docs + `configuration.py:351-359` |
| OT14 | pip config file locations on Windows, Linux and macOS as listed under Observations | **VERIFIED** | Windows paths also observed with `pip config debug`. Linux/macOS are from the docs only (not run on those OSes). The macOS XDG behaviour is 26.2+, not in 25.3 |
| OT15 | `pip config list` prints `<variant>.<key>='<value>'` (e.g. `:env:.index-url='...'`), including unknown keys; `pip config debug` lists `env_var`/`env`/`global`/`site`/`user` with `<path>, exists: <bool>` | **VERIFIED** | probe |
| OT16 | uv 0.13.16 rejects abbreviated long options (`--dry-ru`, `--offl`, `--no-sy`): `error: unexpected argument '--dry-ru' found` + `tip: a similar argument exists: '--dry-run'`, exit 2 | **VERIFIED** | probe |
| OT17 | uv unknown option: `error: unexpected argument '--zz-nope' found` + `tip: to pass '--zz-nope' as a value, use '-- --zz-nope'`, exit 2 | **VERIFIED** | probe |
| OT18 | uv accepts hidden alias `--requirement` (singular) in `uv pip install` and `uv add`; also `--constraint`, `--override`, `--build-constraint` (pip install) and `--constraint` (add) | **VERIFIED** | probe + `lib.rs:1960, 3833, 1335-1379, 3849` |
| OT19 | `uv pip compile` has no `-r/--requirement(s)`; inputs are positional `[SRC_FILE]...` | **VERIFIED** | help + probe (exit 2) |
| OT20 | uv accepts `--opt=value`, attached `-rFILE`, `-r=FILE` (value `FILE`) and stacked `-qq` / `-qqr FILE` | **VERIFIED** | probe |
| OT21 | uv subcommands are not prefix-matched, and `uv pip install` has no alias (`uv pip inst`, `uv pip i`: `unrecognized subcommand`, exit 2). uv does define other subcommand aliases: `uv v`/`uv virtualenv`, `uv pip ls`, `uv tool update`, `uv tool ls` | **VERIFIED** | probe. Verifier correction: the earlier wording "not aliased" was too broad. Aliases come from `lib.rs:450-451, 849, 5141, 5144` at tag 0.13.16, and `--help` probes exit 0. No alias exists for pip install, pip compile, add, lock or sync |
| OT22 | `uv add` has no `--dry-run` (exit 2); `uv lock --dry-run` and `uv pip install --dry-run` exist | **VERIFIED** | help + probe |
| OT23 | uv's other hidden aliases: `--trusted-host`, `--force-reinstall`, `--compile`, `--no-compile`, `--config-settings`, `--raw-sources`, `--unsafe-package`, `--no-exact`, `--preview-feature`; `--user` is visible but an error | **VERIFIED** | uv-cli source at tag 0.13.16 (regex scan; limits under Observations). The verifier re-fetched lib.rs (same ETag) and confirmed every alias line. `uv pip install` accepted `--trusted-host`, `--force-reinstall`, `--compile`, `--no-compile`, `--config-settings` and `--preview-feature`. `--user` gave exit 2 with the quoted message. `--unsafe-package` is accepted only by `uv pip compile` (exit 2 in pip install). `--raw-sources` and `--no-exact` were not probed |
| OT24 | npm 11.9.0 expands unambiguous long-option prefixes, warns `npm warn Expanding --dry to --dry-run. This will stop working in the next major version of npm.` and continues | **VERIFIED** | probe + `nopt-lib.js:264, 307-315`, `@npmcli/config index.js:373, 542-544` |
| OT25 | npm ambiguous prefixes (`--re`, `--aud`) and unknown options are not errors: the key becomes a Boolean `true` with `npm warn Unknown cli config "--re"`; a following non-dash argument becomes a positional (`npm warn "https://example.invalid/" is being parsed as a normal command line argument.`), which `npm install` then treats as a package spec | **VERIFIED** | probe (install requested `https://example.invalid/`); `nopt-lib.js:338-361` |
| OT26 | npm unknown-option exit code depends on the command, not the option (config get 0; install continued to ENOTCACHED, 1) | **VERIFIED** | probe |
| OT27 | npm reads single-dash long options (`-registry=URL`) as long options, with no warning | **VERIFIED** | probe (config get and install); `nopt-lib.js:300, 460` |
| OT28 | npm `--no-<key>` negation works for any key, incl. keys not in the verb's help (`--no-update-notifier` gives `false`) | **VERIFIED** | probe; `nopt-lib.js:302-305` |
| OT29 | npm Boolean options consume a following `true`/`false` token (`--save-dev false`). A type that includes `String` (`browser`) also consumes a following word that does not start with a single dash. `color` (`always / Boolean`) consumes only `always`/`true`/`false`, and `null / Boolean` keys (`yes`, `workspaces`, ...) also consume `null` | **VERIFIED** | probes (verifier re-check appended to `npm-11.9.0_parser-probes.txt`); `nopt-lib.js:363-396`. Verifier correction: the earlier claim that `color` consumes any following non-dash value was false (`--color zzval` left `zzval` as a positional) |
| OT30 | npm combined single-char shorthands expand (`-gD`, `-gED`) | **VERIFIED** | probe; `nopt-lib.js:477-481` |
| OT31 | npm accepts every one of its 170 config keys on every command line (not only those in the verb's `--help`), plus scoped keys like `--@scope:registry=URL` without warning | **VERIFIED** | definitions dump; probes for `--no-update-notifier`, `-C`, `-c`, `--@zzscope:registry`; `loadCLI` parses argv against all definitions (`index.js:364-374`). "Accepts" is at the parser level only: a verb can still refuse a key, e.g. `npm config get workspace -w zz-ws` gave `ENOWORKSPACES`, exit 1 |
| OT32 | npm config env vars: `npm_config_*` (case-insensitive), `_` to `-`; unknown env keys warn `Unknown env config`; project `.npmrc` sets `registry`; CLI overrides project `.npmrc` | **VERIFIED** | probe + `index.js:351-355` + bundled `config.md`. Upper-case on Windows is not proof for POSIX; the regex `/i` is |
| OT33 | npx pre-parser maps `-p` to `--package`, `--shell` to `--script-shell` and `--no-install` to `--yes=false`; unknown non-switch options swallow the next non-dash arg; the first positional ends option parsing | **VERIFIED** | installed `bin/npx-cli.js:66-123` (source only, not executed). The verifier diffed the fixture against the installed file and found no differences. Precision: the known value options (`-p/--package`, `--cache`, `--userconfig`, `-c/--call`, `--shell`) consume the next argument even when it starts with `-` (line 109) |
| OT34 | `npm exec -c/--call '<cmd>'` runs an arbitrary command string; `--script-shell` picks the shell; `--git`, `--node-gyp`, `--editor`, `--browser`, `--viewer`, `--shell` name executables | **VERIFIED** | bundled `npm-exec.md`, `config.md` |
| OT35 | `npm --help` exits 1; `npm <cmd> --help` exits 0 | **VERIFIED** | help captures |
| OT36 | Yarn Classic options (add/install/global) as in the table below; `yarn add global pkg` adds `global` and `pkg` locally | **UNVERIFIED** | docs only; yarn not installed |
| OT37 | Yarn Berry options (add/install/dlx) as in the table below; `-C` is `--caret` (npm's `-C` is `--prefix`) | **UNVERIFIED** | docs only |
| OT38 | pnpm add/install/dlx(pnx) options as in the table below; `-P` is `--save-prod` in `add` but `--prod` in `install` | **UNVERIFIED** | docs only (pnpm v12 docs) |
| OT39 | `https://pnpm.io/cli/dlx` now redirects (308) to `/cli/pnx`; the page lists "Aliases: pnpm dlx, pnpx" | **VERIFIED** | observed HTTP 308 + page text (docs fact, not binary behaviour) |
| OT40 | yarn and pnpm abbreviation / unknown-option / `--opt=value` behaviour | **UNVERIFIED** | not documented on the fetched pages; needs binaries (see below) |

## Option tables (classification is a PROPOSAL; the code owner decides)

Classes:
- **harmless**: a flag with no value that does not change where packages come from or go.
- **takes-a-value**: the shim must skip the next token or the attached `=value`.
- **changes-package-source**: index, registry, find-links, proxy/TLS trust, config file.
- **changes-target**: prefix, target, root, user, global, directory, project, workspace, interpreter.
- **forbidden**: names or runs an arbitrary command or executable.

"Package-name input" in Notes marks options whose value holds more package names (files, groups, editables) that the shim must also read.

Universal parsing facts for the shim:
- pip: unique prefixes of any long option are accepted (OT1, OT4), so match by prefix, not by exact string.
- uv: names must be exact (OT16), but hidden aliases exist (OT18, OT23).
- npm: unique prefixes are accepted with a warning (OT24). Ambiguous or unknown options do not consume a following value; it becomes a positional (OT25). `-x` and `--x` are equivalent (OT27), and every config key is accepted on every verb (OT31).
- All three take options from the environment and config files too: pip OT10-OT13, npm OT32, uv `UV_*` (`[env: ...]` in help).

### pip 25.3: `pip install` (all 70 registered option strings; source: `pip-25.3_install_parser_options.json` + `--help`)

| Option strings (all accepted spellings) | Takes value | Hidden in --help | Proposed class | Notes |
|---|---|---|---|---|
| `-r, --requirement` | yes `<file>` | no | takes-a-value | package-name input (file); env PIP_REQUIREMENT |
| `-c, --constraint` | yes `<file>` | no | takes-a-value | constraints file (pins, adds no names) |
| `--build-constraint` | yes `<file>` | no | takes-a-value | build-deps constraints file |
| `--no-deps, --no-dependencies` | no | no | harmless |  |
| `--pre` | no | no | harmless |  |
| `-e, --editable` | yes `<path/url>` | no | takes-a-value | package-name input (path/VCS URL) |
| `--dry-run` | no | no | harmless |  |
| `-t, --target` | yes `<dir>` | no | changes-target |  |
| `--platform` | yes `<platform>` | no | takes-a-value |  |
| `--python-version` | yes `<python_version>` | no | takes-a-value |  |
| `--implementation` | yes `<implementation>` | no | takes-a-value |  |
| `--abi` | yes `<abi>` | no | takes-a-value |  |
| `--user` | no | no | changes-target |  |
| `--no-user` | no | yes | changes-target | hidden |
| `--root` | yes `<dir>` | no | changes-target |  |
| `--prefix` | yes `<dir>` | no | changes-target |  |
| `--src, --source, --source-dir, --source-directory` | yes `<dir>` | no | changes-target | aliases --source/--source-dir/--source-directory |
| `-U, --upgrade` | no | no | harmless |  |
| `--upgrade-strategy` | yes `<upgrade_strategy>` | no | takes-a-value |  |
| `--force-reinstall` | no | no | harmless |  |
| `-I, --ignore-installed` | no | no | harmless |  |
| `--ignore-requires-python` | no | no | harmless |  |
| `--no-build-isolation` | no | no | harmless |  |
| `--use-pep517` | no | yes | harmless | hidden |
| `--check-build-dependencies` | no | no | harmless |  |
| `--break-system-packages` | no | no | changes-target |  |
| `-C, --config-settings` | yes `<settings>` | no | takes-a-value |  |
| `--compile` | no | no | harmless |  |
| `--no-compile` | no | no | harmless |  |
| `--no-warn-script-location` | no | no | harmless |  |
| `--no-warn-conflicts` | no | no | harmless |  |
| `--no-binary` | yes `<format_control>` | no | takes-a-value |  |
| `--only-binary` | yes `<format_control>` | no | takes-a-value |  |
| `--prefer-binary` | no | no | harmless |  |
| `--require-hashes` | no | no | harmless |  |
| `--progress-bar` | yes `<progress_bar>` | no | takes-a-value |  |
| `--root-user-action` | yes `<root_user_action>` | no | takes-a-value |  |
| `--report` | yes `<file>` | no | takes-a-value | writes a file (or stdout with -) |
| `--group` | yes `<[path:]group>` | no | takes-a-value | package-name input (pyproject dependency-group) |
| `--no-clean` | no | no | harmless |  |
| `-i, --index-url, --pypi-url` | yes `<url>` | no | changes-package-source | hidden alias --pypi-url (probed) |
| `--extra-index-url` | yes `<url>` | no | changes-package-source |  |
| `--no-index` | no | no | changes-package-source | restricts sources to --find-links |
| `-f, --find-links` | yes `<url>` | no | changes-package-source |  |
| `-h, --help` | no | no | harmless | prints help, exits 0 |
| `--debug` | no | no | harmless |  |
| `--isolated` | no | no | changes-package-source | ignores PIP_<OPTION> env and user config; still loads `PIP_CONFIG_FILE`, global and site config (OT12) |
| `--require-virtualenv, --require-venv` | no | no | harmless |  |
| `--python` | yes `<python>` | no | changes-target | re-runs pip under the given interpreter; owner may prefer forbidden |
| `-v, --verbose` | no | no | harmless | count; combinable (-vv, -qqr FILE probed) |
| `-V, --version` | no | no | harmless |  |
| `-q, --quiet` | no | no | harmless | count; combinable |
| `--log, --log-file, --local-log` | yes `<path>` | no | takes-a-value | writes a file |
| `--no-input` | no | no | harmless |  |
| `--keyring-provider` | yes `<keyring_provider>` | no | changes-package-source |  |
| `--proxy` | yes `<proxy>` | no | changes-package-source |  |
| `--retries` | yes `<retries>` | no | takes-a-value |  |
| `--timeout, --default-timeout` | yes `<sec>` | no | takes-a-value |  |
| `--exists-action` | yes `<action>` | no | takes-a-value |  |
| `--trusted-host` | yes `<hostname>` | no | changes-package-source |  |
| `--cert` | yes `<path>` | no | changes-package-source |  |
| `--client-cert` | yes `<path>` | no | changes-package-source |  |
| `--cache-dir` | yes `<dir>` | no | takes-a-value |  |
| `--no-cache-dir` | no | no | harmless |  |
| `--disable-pip-version-check` | no | no | harmless |  |
| `--no-color` | no | no | harmless |  |
| `--no-python-version-warning` | no | yes | harmless | hidden no-op |
| `--use-feature` | yes `<feature>` | no | takes-a-value |  |
| `--use-deprecated` | yes `<feature>` | no | takes-a-value |  |
| `--resume-retries` | yes `<resume_retries>` | no | takes-a-value |  |
### uv 0.13.16: `uv pip install`

Rows come from the source scan joined with `--help` metavars. Global options apply to all uv commands.

| Option strings (incl. hidden aliases) | Takes value | Hidden in --help | Proposed class | Notes |
|---|---|---|---|---|
| `-r, --requirements, --requirement` | yes `<REQUIREMENTS>` | no | takes-a-value | package-name input (file); hidden alias --requirement (probed) |
| `-e, --editable` | yes `<EDITABLE>` | no | takes-a-value | package-name input (path) |
| `--no-editable` | no | no | harmless |  |
| `--no-editable-package` | yes `<NO_EDITABLE_PACKAGE>` | no | takes-a-value |  |
| `-c, --constraints, --constraint` | yes `<CONSTRAINTS>` | no | takes-a-value | hidden alias --constraint (probed) |
| `--overrides, --override` | yes `<OVERRIDES>` | no | takes-a-value | hidden alias --override (probed on pip install) |
| `--excludes, --exclude` | yes `<EXCLUDES>` | no | takes-a-value | hidden alias --exclude |
| `-b, --build-constraints, --build-constraint` | yes `<BUILD_CONSTRAINTS>` | no | takes-a-value | hidden alias --build-constraint (probed on pip install) |
| `--extra` | yes `<EXTRA>` | no | takes-a-value |  |
| `--all-extras` | no | no | harmless |  |
| `--no-all-extras` | no | yes | harmless |  |
| `--group` | yes `<GROUP>` | no | takes-a-value | package-name input (dependency group) |
| `--index` | yes `<INDEX>` | no | changes-package-source |  |
| `--default-index` | yes `<DEFAULT_INDEX>` | no | changes-package-source |  |
| `-i, --index-url` | yes `<INDEX_URL>` | no | changes-package-source |  |
| `--extra-index-url` | yes `<EXTRA_INDEX_URL>` | no | changes-package-source |  |
| `-f, --find-links` | yes `<FIND_LINKS>` | no | changes-package-source |  |
| `--no-index` | no | no | changes-package-source |  |
| `-U, --upgrade` | no | no | harmless |  |
| `--no-upgrade` | no | yes | harmless |  |
| `-P, --upgrade-package` | yes `<UPGRADE_PACKAGE>` | no | takes-a-value |  |
| `--upgrade-group` | yes `<UPGRADE_GROUP>` | no | takes-a-value |  |
| `--reinstall, --force-reinstall` | no | no | harmless | alias --force-reinstall |
| `--no-reinstall` | no | yes | harmless |  |
| `--reinstall-package` | yes `<REINSTALL_PACKAGE>` | no | takes-a-value |  |
| `--index-strategy` | yes `<INDEX_STRATEGY>` | no | changes-package-source |  |
| `--keyring-provider` | yes `<KEYRING_PROVIDER>` | no | changes-package-source |  |
| `--resolution` | yes `<RESOLUTION>` | no | takes-a-value |  |
| `--prerelease` | yes `<PRERELEASE>` | no | takes-a-value |  |
| `--prerelease-package` | yes `<PRERELEASE_PACKAGE>` | no | takes-a-value |  |
| `--pre` | no | yes | harmless |  |
| `--fork-strategy` | yes `<FORK_STRATEGY>` | no | takes-a-value |  |
| `-C, --config-setting, --config-settings` | yes `<CONFIG_SETTING>` | no | takes-a-value | alias --config-settings |
| `--config-settings-package` | yes `<CONFIG_SETTINGS_PACKAGE>` | no | takes-a-value |  |
| `--no-build-isolation` | no | no | harmless |  |
| `--build-isolation` | no | yes | harmless |  |
| `--no-build-isolation-package` | yes `<NO_BUILD_ISOLATION_PACKAGE>` | no | takes-a-value |  |
| `--exclude-newer` | yes `<EXCLUDE_NEWER>` | no | takes-a-value |  |
| `--exclude-newer-package` | yes `<EXCLUDE_NEWER_PACKAGE>` | no | takes-a-value |  |
| `--link-mode` | yes `<LINK_MODE>` | no | takes-a-value |  |
| `--compile-bytecode, --compile` | no | no | harmless | alias --compile |
| `--no-compile-bytecode, --no-compile` | no | yes | harmless | alias --no-compile |
| `--no-sources` | no | no | changes-package-source |  |
| `--no-sources-package` | yes `<NO_SOURCES_PACKAGE>` | no | changes-package-source |  |
| `--refresh` | no | no | harmless |  |
| `--no-refresh` | no | yes | harmless |  |
| `--refresh-package` | yes `<REFRESH_PACKAGE>` | no | takes-a-value |  |
| `--no-deps` | no | no | harmless |  |
| `--deps` | no | yes | harmless |  |
| `--require-hashes` | no | no | harmless |  |
| `--no-require-hashes` | no | yes | harmless |  |
| `--verify-hashes` | no | yes | harmless |  |
| `--no-verify-hashes` | no | no | harmless |  |
| `--require-build-hashes` | no | no | harmless |  |
| `--no-require-build-hashes` | no | yes | harmless |  |
| `-p, --python` | yes `<PYTHON>` | no | changes-target | selects interpreter/environment |
| `--system` | no | no | changes-target |  |
| `--no-system` | no | yes | harmless |  |
| `--break-system-packages` | no | no | changes-target |  |
| `--no-break-system-packages` | no | no | harmless |  |
| `-t, --target` | yes `<TARGET>` | no | changes-target |  |
| `--prefix` | yes `<PREFIX>` | no | changes-target |  |
| `--no-build` | no | no | harmless |  |
| `--build` | no | yes | harmless |  |
| `--no-binary` | yes `<NO_BINARY>` | no | takes-a-value |  |
| `--only-binary` | yes `<ONLY_BINARY>` | no | takes-a-value |  |
| `--python-version` | yes `<PYTHON_VERSION>` | no | takes-a-value |  |
| `--python-platform` | yes `<PYTHON_PLATFORM>` | no | takes-a-value |  |
| `--inexact, --no-exact` | no | yes | harmless | alias --no-exact |
| `--exact` | no | no | harmless |  |
| `--strict` | no | no | harmless |  |
| `--no-strict` | no | yes | harmless |  |
| `--dry-run` | no | no | harmless |  |
| `--check` | no | no | harmless |  |
| `--output-format` | yes `<OUTPUT_FORMAT>` | no | takes-a-value |  |
| `--torch-backend` | yes `<TORCH_BACKEND>` | no | changes-package-source | selects a PyTorch index |
| `--disable-pip-version-check` | no | yes | harmless |  |
| `--user` | no | no | harmless | visible but rejected: "pip's `--user` is unsupported" (compat.rs) |
| `--python-preference` | yes | yes | takes-a-value |  |
| `--managed-python` | no | no | harmless |  |
| `--no-managed-python` | no | no | harmless |  |
| `--allow-python-downloads` | no | yes | harmless |  |
| `--no-python-downloads` | no | no | harmless |  |
| `--python-fetch` | yes | yes | takes-a-value |  |
| `-q, --quiet` | no | no | harmless | count; -qq probed |
| `-v, --verbose` | no | no | harmless | count |
| `--no-color` | no | yes | harmless |  |
| `--color` | yes `<COLOR_CHOICE>` | no | takes-a-value |  |
| `--native-tls` | no | yes | changes-package-source |  |
| `--no-native-tls` | no | yes | changes-package-source |  |
| `--system-certs` | no | no | changes-package-source |  |
| `--no-system-certs` | no | yes | changes-package-source |  |
| `--offline` | no | no | harmless | probe flag |
| `--no-offline` | no | yes | harmless |  |
| `--allow-insecure-host, --trusted-host` | yes `<ALLOW_INSECURE_HOST>` | no | changes-package-source | alias --trusted-host |
| `--preview` | no | yes | harmless |  |
| `--no-preview` | no | yes | harmless |  |
| `--preview-features, --preview-feature` | yes | yes | takes-a-value | alias --preview-feature |
| `--variants-target` | yes | yes | changes-target |  |
| `--isolated` | no | yes | changes-package-source |  |
| `--show-settings` | no | yes | harmless |  |
| `--no-progress` | no | no | harmless |  |
| `--no-installer-metadata` | no | yes | harmless |  |
| `--directory` | yes `<DIRECTORY>` | no | changes-target |  |
| `--project` | yes `<PROJECT>` | no | changes-target |  |
| `--cert` | yes `<FILE>` | no | changes-package-source | from --help only (struct outside lib.rs scan) |
| `-n, --no-cache` | no | no | harmless | from --help only (struct outside lib.rs scan) |
| `--cache-dir` | yes `<CACHE_DIR>` | no | takes-a-value | from --help only (struct outside lib.rs scan) |
| `--config-file` | yes `<CONFIG_FILE>` | no | changes-package-source | uv.toml path |
| `--no-config` | no | no | changes-package-source | skips pyproject/uv.toml discovery |
| `-h, --help` | no | no | harmless | from --help only (struct outside lib.rs scan) |
### uv 0.13.16: `uv add`

| Option strings (incl. hidden aliases) | Takes value | Hidden in --help | Proposed class | Notes |
|---|---|---|---|---|
| `-r, --requirements, --requirement` | yes `<REQUIREMENTS>` | no | takes-a-value | package-name input (file); hidden alias --requirement (probed) |
| `-c, --constraints, --constraint` | yes `<CONSTRAINTS>` | no | takes-a-value | hidden alias --constraint (probed) |
| `-m, --marker` | yes `<MARKER>` | no | takes-a-value |  |
| `--dev` | no | no | harmless |  |
| `--optional` | yes `<OPTIONAL>` | no | takes-a-value |  |
| `--group` | yes `<GROUP>` | no | takes-a-value | dependency group to write to (not a name input here) |
| `--editable` | no | no | harmless | flag in `uv add` (marks added requirements editable) |
| `--no-editable` | no | yes | harmless |  |
| `--no-editable-package` | yes | yes | takes-a-value |  |
| `--raw, --raw-sources` | no | no | harmless | alias --raw-sources |
| `--bounds` | yes `<BOUNDS>` | no | takes-a-value |  |
| `--rev` | yes `<REV>` | no | takes-a-value |  |
| `--tag` | yes `<TAG>` | no | takes-a-value |  |
| `--branch` | yes `<BRANCH>` | no | takes-a-value |  |
| `--lfs` | no | no | harmless |  |
| `--extra` | yes `<EXTRA>` | no | takes-a-value |  |
| `--no-sync` | no | no | harmless |  |
| `--locked` | no | no | harmless |  |
| `--no-locked` | no | yes | harmless |  |
| `--frozen` | no | no | harmless |  |
| `--no-frozen` | no | yes | harmless |  |
| `--active` | no | no | changes-target |  |
| `--no-active` | no | yes | harmless |  |
| `--index` | yes `<INDEX>` | no | changes-package-source |  |
| `--default-index` | yes `<DEFAULT_INDEX>` | no | changes-package-source |  |
| `-i, --index-url` | yes `<INDEX_URL>` | no | changes-package-source |  |
| `--extra-index-url` | yes `<EXTRA_INDEX_URL>` | no | changes-package-source |  |
| `-f, --find-links` | yes `<FIND_LINKS>` | no | changes-package-source |  |
| `--no-index` | no | no | changes-package-source |  |
| `-U, --upgrade` | no | no | harmless |  |
| `--no-upgrade` | no | yes | harmless |  |
| `-P, --upgrade-package` | yes `<UPGRADE_PACKAGE>` | no | takes-a-value |  |
| `--upgrade-group` | yes `<UPGRADE_GROUP>` | no | takes-a-value |  |
| `--reinstall, --force-reinstall` | no | no | harmless | alias --force-reinstall |
| `--no-reinstall` | no | yes | harmless |  |
| `--reinstall-package` | yes `<REINSTALL_PACKAGE>` | no | takes-a-value |  |
| `--index-strategy` | yes `<INDEX_STRATEGY>` | no | changes-package-source |  |
| `--keyring-provider` | yes `<KEYRING_PROVIDER>` | no | changes-package-source |  |
| `--resolution` | yes `<RESOLUTION>` | no | takes-a-value |  |
| `--prerelease` | yes `<PRERELEASE>` | no | takes-a-value |  |
| `--prerelease-package` | yes `<PRERELEASE_PACKAGE>` | no | takes-a-value |  |
| `--pre` | no | yes | harmless |  |
| `--fork-strategy` | yes `<FORK_STRATEGY>` | no | takes-a-value |  |
| `-C, --config-setting, --config-settings` | yes `<CONFIG_SETTING>` | no | takes-a-value | alias --config-settings |
| `--config-settings-package` | yes `<CONFIG_SETTINGS_PACKAGE>` | no | takes-a-value |  |
| `--no-build-isolation` | no | no | harmless |  |
| `--build-isolation` | no | yes | harmless |  |
| `--no-build-isolation-package` | yes `<NO_BUILD_ISOLATION_PACKAGE>` | no | takes-a-value |  |
| `--exclude-newer` | yes `<EXCLUDE_NEWER>` | no | takes-a-value |  |
| `--exclude-newer-package` | yes `<EXCLUDE_NEWER_PACKAGE>` | no | takes-a-value |  |
| `--link-mode` | yes `<LINK_MODE>` | no | takes-a-value |  |
| `--compile-bytecode, --compile` | no | no | harmless | alias --compile |
| `--no-compile-bytecode, --no-compile` | no | yes | harmless | alias --no-compile |
| `--no-sources` | no | no | changes-package-source |  |
| `--no-sources-package` | yes `<NO_SOURCES_PACKAGE>` | no | changes-package-source |  |
| `--no-build` | no | no | harmless |  |
| `--build` | no | yes | harmless |  |
| `--no-build-package` | yes `<NO_BUILD_PACKAGE>` | no | takes-a-value |  |
| `--no-binary` | no | no | harmless |  |
| `--binary` | no | yes | harmless |  |
| `--no-binary-package` | yes `<NO_BINARY_PACKAGE>` | no | takes-a-value |  |
| `--require-build-hashes` | no | no | harmless |  |
| `--no-require-build-hashes` | no | no | harmless |  |
| `--refresh` | no | no | harmless |  |
| `--no-refresh` | no | yes | harmless |  |
| `--refresh-package` | yes `<REFRESH_PACKAGE>` | no | takes-a-value |  |
| `--package` | yes `<PACKAGE>` | no | changes-target | workspace member to modify (uv add) |
| `--script` | yes `<SCRIPT>` | no | changes-target | PEP 723 script to modify |
| `-p, --python` | yes `<PYTHON>` | no | changes-target | selects interpreter/environment |
| `--workspace` | no | no | harmless |  |
| `--no-workspace` | no | no | harmless |  |
| `--no-install-project` | no | no | harmless |  |
| `--only-install-project` | no | yes | harmless |  |
| `--no-install-workspace` | no | no | harmless |  |
| `--only-install-workspace` | no | yes | harmless |  |
| `--no-install-local` | no | no | harmless |  |
| `--only-install-local` | no | yes | harmless |  |
| `--no-install-package` | yes `<NO_INSTALL_PACKAGE>` | no | takes-a-value |  |
| `--only-install-package` | yes | yes | takes-a-value |  |
| `--python-preference` | yes | yes | takes-a-value |  |
| `--managed-python` | no | no | harmless |  |
| `--no-managed-python` | no | no | harmless |  |
| `--allow-python-downloads` | no | yes | harmless |  |
| `--no-python-downloads` | no | no | harmless |  |
| `--python-fetch` | yes | yes | takes-a-value |  |
| `-q, --quiet` | no | no | harmless | count; -qq probed |
| `-v, --verbose` | no | no | harmless | count |
| `--no-color` | no | yes | harmless |  |
| `--color` | yes `<COLOR_CHOICE>` | no | takes-a-value |  |
| `--native-tls` | no | yes | changes-package-source |  |
| `--no-native-tls` | no | yes | changes-package-source |  |
| `--system-certs` | no | no | changes-package-source |  |
| `--no-system-certs` | no | yes | changes-package-source |  |
| `--offline` | no | no | harmless | probe flag |
| `--no-offline` | no | yes | harmless |  |
| `--allow-insecure-host, --trusted-host` | yes `<ALLOW_INSECURE_HOST>` | no | changes-package-source | alias --trusted-host |
| `--preview` | no | yes | harmless |  |
| `--no-preview` | no | yes | harmless |  |
| `--preview-features, --preview-feature` | yes | yes | takes-a-value | alias --preview-feature |
| `--variants-target` | yes | yes | changes-target |  |
| `--isolated` | no | yes | changes-package-source |  |
| `--show-settings` | no | yes | harmless |  |
| `--no-progress` | no | no | harmless |  |
| `--no-installer-metadata` | no | yes | harmless |  |
| `--directory` | yes `<DIRECTORY>` | no | changes-target |  |
| `--project` | yes `<PROJECT>` | no | changes-target |  |
| `-n, --no-cache` | no | no | harmless | from --help only (struct outside lib.rs scan) |
| `--cache-dir` | yes `<CACHE_DIR>` | no | takes-a-value | from --help only (struct outside lib.rs scan) |
| `--config-file` | yes `<CONFIG_FILE>` | no | changes-package-source | uv.toml path |
| `--no-config` | no | no | changes-package-source | skips pyproject/uv.toml discovery |
| `-h, --help` | no | no | harmless | from --help only (struct outside lib.rs scan) |
### uv 0.13.16: `uv pip compile`

| Option strings (incl. hidden aliases) | Takes value | Hidden in --help | Proposed class | Notes |
|---|---|---|---|---|
| `-c, --constraints, --constraint` | yes `<CONSTRAINTS>` | no | takes-a-value | hidden alias --constraint (probed) |
| `--overrides, --override` | yes `<OVERRIDES>` | no | takes-a-value | hidden alias --override (probed on pip install) |
| `--excludes, --exclude` | yes `<EXCLUDES>` | no | takes-a-value | hidden alias --exclude |
| `-b, --build-constraints, --build-constraint` | yes `<BUILD_CONSTRAINTS>` | no | takes-a-value | hidden alias --build-constraint (probed on pip install) |
| `--require-build-hashes` | no | no | harmless |  |
| `--no-require-build-hashes` | no | yes | harmless |  |
| `--extra` | yes `<EXTRA>` | no | takes-a-value |  |
| `--all-extras` | no | no | harmless |  |
| `--no-all-extras` | no | yes | harmless |  |
| `--group` | yes `<GROUP>` | no | takes-a-value | package-name input (dependency group) |
| `--index` | yes `<INDEX>` | no | changes-package-source |  |
| `--default-index` | yes `<DEFAULT_INDEX>` | no | changes-package-source |  |
| `-i, --index-url` | yes `<INDEX_URL>` | no | changes-package-source |  |
| `--extra-index-url` | yes `<EXTRA_INDEX_URL>` | no | changes-package-source |  |
| `-f, --find-links` | yes `<FIND_LINKS>` | no | changes-package-source |  |
| `--no-index` | no | no | changes-package-source |  |
| `-U, --upgrade` | no | no | harmless |  |
| `--no-upgrade` | no | yes | harmless |  |
| `-P, --upgrade-package` | yes `<UPGRADE_PACKAGE>` | no | takes-a-value |  |
| `--upgrade-group` | yes `<UPGRADE_GROUP>` | no | takes-a-value |  |
| `--index-strategy` | yes `<INDEX_STRATEGY>` | no | changes-package-source |  |
| `--keyring-provider` | yes `<KEYRING_PROVIDER>` | no | changes-package-source |  |
| `--resolution` | yes `<RESOLUTION>` | no | takes-a-value |  |
| `--prerelease` | yes `<PRERELEASE>` | no | takes-a-value |  |
| `--prerelease-package` | yes `<PRERELEASE_PACKAGE>` | no | takes-a-value |  |
| `--pre` | no | yes | harmless |  |
| `--fork-strategy` | yes `<FORK_STRATEGY>` | no | takes-a-value |  |
| `-C, --config-setting, --config-settings` | yes `<CONFIG_SETTING>` | no | takes-a-value | alias --config-settings |
| `--config-settings-package` | yes `<CONFIG_SETTINGS_PACKAGE>` | no | takes-a-value |  |
| `--no-build-isolation` | no | no | harmless |  |
| `--build-isolation` | no | yes | harmless |  |
| `--no-build-isolation-package` | yes `<NO_BUILD_ISOLATION_PACKAGE>` | no | takes-a-value |  |
| `--exclude-newer` | yes `<EXCLUDE_NEWER>` | no | takes-a-value |  |
| `--exclude-newer-package` | yes `<EXCLUDE_NEWER_PACKAGE>` | no | takes-a-value |  |
| `--link-mode` | yes `<LINK_MODE>` | no | takes-a-value |  |
| `--no-sources` | no | no | changes-package-source |  |
| `--no-sources-package` | yes `<NO_SOURCES_PACKAGE>` | no | changes-package-source |  |
| `--refresh` | no | no | harmless |  |
| `--no-refresh` | no | yes | harmless |  |
| `--refresh-package` | yes `<REFRESH_PACKAGE>` | no | takes-a-value |  |
| `--no-deps` | no | no | harmless |  |
| `--deps` | no | yes | harmless |  |
| `-o, --output-file` | yes `<OUTPUT_FILE>` | no | takes-a-value |  |
| `--format` | yes `<FORMAT>` | no | takes-a-value |  |
| `--no-strip-extras` | no | no | harmless |  |
| `--strip-extras` | no | yes | harmless |  |
| `--no-strip-markers` | no | no | harmless |  |
| `--strip-markers` | no | yes | harmless |  |
| `--no-annotate` | no | no | harmless |  |
| `--annotate` | no | yes | harmless |  |
| `--no-header` | no | no | harmless |  |
| `--header` | no | yes | harmless |  |
| `--annotation-style` | yes `<ANNOTATION_STYLE>` | no | takes-a-value |  |
| `--custom-compile-command` | yes `<CUSTOM_COMPILE_COMMAND>` | no | takes-a-value |  |
| `-p, --python` | yes `<PYTHON>` | no | changes-target | selects interpreter/environment |
| `--system` | no | no | changes-target |  |
| `--no-system` | no | yes | harmless |  |
| `--generate-hashes` | no | no | harmless |  |
| `--no-generate-hashes` | no | yes | harmless |  |
| `--no-build` | no | no | harmless |  |
| `--build` | no | yes | harmless |  |
| `--no-binary` | yes `<NO_BINARY>` | no | takes-a-value |  |
| `--only-binary` | yes `<ONLY_BINARY>` | no | takes-a-value |  |
| `--python-version` | yes `<PYTHON_VERSION>` | no | takes-a-value |  |
| `--python-platform` | yes `<PYTHON_PLATFORM>` | no | takes-a-value |  |
| `--universal` | no | no | harmless |  |
| `--no-universal` | no | yes | harmless |  |
| `--no-emit-package, --unsafe-package` | yes `<NO_EMIT_PACKAGE>` | no | takes-a-value | alias --unsafe-package |
| `--emit-index-url` | no | no | harmless |  |
| `--no-emit-index-url` | no | yes | harmless |  |
| `--emit-find-links` | no | no | harmless |  |
| `--no-emit-find-links` | no | yes | harmless |  |
| `--emit-build-options` | no | no | harmless |  |
| `--no-emit-build-options` | no | yes | harmless |  |
| `--emit-marker-expression` | no | yes | harmless |  |
| `--no-emit-marker-expression` | no | yes | harmless |  |
| `--emit-index-annotation` | no | no | harmless |  |
| `--no-emit-index-annotation` | no | yes | harmless |  |
| `--torch-backend` | yes `<TORCH_BACKEND>` | no | changes-package-source | selects a PyTorch index |
| `--allow-unsafe` | no | yes | harmless |  |
| `--no-allow-unsafe` | no | yes | harmless |  |
| `--reuse-hashes` | no | yes | harmless |  |
| `--no-reuse-hashes` | no | yes | harmless |  |
| `--resolver` | yes | yes | takes-a-value |  |
| `--max-rounds` | yes | yes | takes-a-value |  |
| `--client-cert` | yes | yes | takes-a-value |  |
| `--emit-trusted-host` | no | yes | harmless |  |
| `--no-emit-trusted-host` | no | yes | harmless |  |
| `--config` | yes | yes | takes-a-value |  |
| `--no-config` | no | yes | changes-package-source | skips pyproject/uv.toml discovery |
| `--emit-options` | no | yes | harmless |  |
| `--no-emit-options` | no | yes | harmless |  |
| `--pip-args` | yes | yes | takes-a-value |  |
| `--python-preference` | yes | yes | takes-a-value |  |
| `--managed-python` | no | no | harmless |  |
| `--no-managed-python` | no | no | harmless |  |
| `--allow-python-downloads` | no | yes | harmless |  |
| `--no-python-downloads` | no | no | harmless |  |
| `--python-fetch` | yes | yes | takes-a-value |  |
| `-q, --quiet` | no | no | harmless | count; -qq probed |
| `-v, --verbose` | no | no | harmless | count |
| `--no-color` | no | yes | harmless |  |
| `--color` | yes `<COLOR_CHOICE>` | no | takes-a-value |  |
| `--native-tls` | no | yes | changes-package-source |  |
| `--no-native-tls` | no | yes | changes-package-source |  |
| `--system-certs` | no | no | changes-package-source |  |
| `--no-system-certs` | no | yes | changes-package-source |  |
| `--offline` | no | no | harmless | probe flag |
| `--no-offline` | no | yes | harmless |  |
| `--allow-insecure-host, --trusted-host` | yes `<ALLOW_INSECURE_HOST>` | no | changes-package-source | alias --trusted-host |
| `--preview` | no | yes | harmless |  |
| `--no-preview` | no | yes | harmless |  |
| `--preview-features, --preview-feature` | yes | yes | takes-a-value | alias --preview-feature |
| `--variants-target` | yes | yes | changes-target |  |
| `--isolated` | no | yes | changes-package-source |  |
| `--show-settings` | no | yes | harmless |  |
| `--no-progress` | no | no | harmless |  |
| `--no-installer-metadata` | no | yes | harmless |  |
| `--directory` | yes `<DIRECTORY>` | no | changes-target |  |
| `--project` | yes `<PROJECT>` | no | changes-target |  |
| `--cert` | yes `<FILE>` | no | changes-package-source | from --help only (struct outside lib.rs scan) |
| `-n, --no-cache` | no | no | harmless | from --help only (struct outside lib.rs scan) |
| `--cache-dir` | yes `<CACHE_DIR>` | no | takes-a-value | from --help only (struct outside lib.rs scan) |
| `--config-file` | yes `<CONFIG_FILE>` | no | changes-package-source | uv.toml path |
| `-h, --help` | no | no | harmless | from --help only (struct outside lib.rs scan) |
### uv 0.13.16: `uv lock`

| Option strings (incl. hidden aliases) | Takes value | Hidden in --help | Proposed class | Notes |
|---|---|---|---|---|
| `--check` | no | no | harmless |  |
| `--locked` | no | yes | harmless |  |
| `--no-locked` | no | yes | harmless |  |
| `--check-exists` | no | no | harmless |  |
| `--frozen` | no | yes | harmless |  |
| `--no-frozen` | no | yes | harmless |  |
| `--dry-run` | no | no | harmless |  |
| `--script` | yes `<SCRIPT>` | no | changes-target | PEP 723 script to modify |
| `--index` | yes `<INDEX>` | no | changes-package-source |  |
| `--default-index` | yes `<DEFAULT_INDEX>` | no | changes-package-source |  |
| `-i, --index-url` | yes `<INDEX_URL>` | no | changes-package-source |  |
| `--extra-index-url` | yes `<EXTRA_INDEX_URL>` | no | changes-package-source |  |
| `-f, --find-links` | yes `<FIND_LINKS>` | no | changes-package-source |  |
| `--no-index` | no | no | changes-package-source |  |
| `-U, --upgrade` | no | no | harmless |  |
| `--no-upgrade` | no | yes | harmless |  |
| `-P, --upgrade-package` | yes `<UPGRADE_PACKAGE>` | no | takes-a-value |  |
| `--upgrade-group` | yes `<UPGRADE_GROUP>` | no | takes-a-value |  |
| `--index-strategy` | yes `<INDEX_STRATEGY>` | no | changes-package-source |  |
| `--keyring-provider` | yes `<KEYRING_PROVIDER>` | no | changes-package-source |  |
| `--resolution` | yes `<RESOLUTION>` | no | takes-a-value |  |
| `--prerelease` | yes `<PRERELEASE>` | no | takes-a-value |  |
| `--prerelease-package` | yes `<PRERELEASE_PACKAGE>` | no | takes-a-value |  |
| `--pre` | no | yes | harmless |  |
| `--fork-strategy` | yes `<FORK_STRATEGY>` | no | takes-a-value |  |
| `-C, --config-setting, --config-settings` | yes `<CONFIG_SETTING>` | no | takes-a-value | alias --config-settings |
| `--config-settings-package` | yes `<CONFIG_SETTINGS_PACKAGE>` | no | takes-a-value |  |
| `--no-build-isolation` | no | no | harmless |  |
| `--build-isolation` | no | yes | harmless |  |
| `--no-build-isolation-package` | yes `<NO_BUILD_ISOLATION_PACKAGE>` | no | takes-a-value |  |
| `--exclude-newer` | yes `<EXCLUDE_NEWER>` | no | takes-a-value |  |
| `--exclude-newer-package` | yes `<EXCLUDE_NEWER_PACKAGE>` | no | takes-a-value |  |
| `--link-mode` | yes `<LINK_MODE>` | no | takes-a-value |  |
| `--no-sources` | no | no | changes-package-source |  |
| `--no-sources-package` | yes `<NO_SOURCES_PACKAGE>` | no | changes-package-source |  |
| `--no-build` | no | no | harmless |  |
| `--build` | no | yes | harmless |  |
| `--no-build-package` | yes `<NO_BUILD_PACKAGE>` | no | takes-a-value |  |
| `--no-binary` | no | no | harmless |  |
| `--binary` | no | yes | harmless |  |
| `--no-binary-package` | yes `<NO_BINARY_PACKAGE>` | no | takes-a-value |  |
| `--require-build-hashes` | no | no | harmless |  |
| `--no-require-build-hashes` | no | no | harmless |  |
| `--refresh` | no | no | harmless |  |
| `--no-refresh` | no | yes | harmless |  |
| `--refresh-package` | yes `<REFRESH_PACKAGE>` | no | takes-a-value |  |
| `-p, --python` | yes `<PYTHON>` | no | changes-target | selects interpreter/environment |
| `--python-preference` | yes | yes | takes-a-value |  |
| `--managed-python` | no | no | harmless |  |
| `--no-managed-python` | no | no | harmless |  |
| `--allow-python-downloads` | no | yes | harmless |  |
| `--no-python-downloads` | no | no | harmless |  |
| `--python-fetch` | yes | yes | takes-a-value |  |
| `-q, --quiet` | no | no | harmless | count; -qq probed |
| `-v, --verbose` | no | no | harmless | count |
| `--no-color` | no | yes | harmless |  |
| `--color` | yes `<COLOR_CHOICE>` | no | takes-a-value |  |
| `--native-tls` | no | yes | changes-package-source |  |
| `--no-native-tls` | no | yes | changes-package-source |  |
| `--system-certs` | no | no | changes-package-source |  |
| `--no-system-certs` | no | yes | changes-package-source |  |
| `--offline` | no | no | harmless | probe flag |
| `--no-offline` | no | yes | harmless |  |
| `--allow-insecure-host, --trusted-host` | yes `<ALLOW_INSECURE_HOST>` | no | changes-package-source | alias --trusted-host |
| `--preview` | no | yes | harmless |  |
| `--no-preview` | no | yes | harmless |  |
| `--preview-features, --preview-feature` | yes | yes | takes-a-value | alias --preview-feature |
| `--variants-target` | yes | yes | changes-target |  |
| `--isolated` | no | yes | changes-package-source |  |
| `--show-settings` | no | yes | harmless |  |
| `--no-progress` | no | no | harmless |  |
| `--no-installer-metadata` | no | yes | harmless |  |
| `--directory` | yes `<DIRECTORY>` | no | changes-target |  |
| `--project` | yes `<PROJECT>` | no | changes-target |  |
| `-n, --no-cache` | no | no | harmless | from --help only (struct outside lib.rs scan) |
| `--cache-dir` | yes `<CACHE_DIR>` | no | takes-a-value | from --help only (struct outside lib.rs scan) |
| `--config-file` | yes `<CONFIG_FILE>` | no | changes-package-source | uv.toml path |
| `--no-config` | no | no | changes-package-source | skips pyproject/uv.toml discovery |
| `-h, --help` | no | no | harmless | from --help only (struct outside lib.rs scan) |
### npm 11.9.0: `npm install` (aliases `add, i, in, ins, inst, insta, instal, isnt, isnta, isntal, isntall`), options listed in `--help`

| Option strings (from `--help` + definitions) | Takes value | Proposed class | Notes |
|---|---|---|---|
| `-S, --save, --no-save` | no | harmless |  |
| `-P, --save-prod, --no-save-prod` | no | harmless |  |
| `-D, --save-dev, --no-save-dev` | no | harmless |  |
| `-O, --save-optional, --no-save-optional` | no | harmless |  |
| `--save-peer, --no-save-peer` | no | harmless |  |
| `-B, --save-bundle, --no-save-bundle` | no | harmless |  |
| `-E, --save-exact, --no-save-exact` | no | harmless |  |
| `-g, --global, --no-global` | no | changes-target |  |
| `--install-strategy` | yes | takes-a-value |  |
| `--legacy-bundling, --no-legacy-bundling` | no | harmless |  |
| `--global-style, --no-global-style` | no | harmless |  |
| `--omit` | yes | takes-a-value |  |
| `--include` | yes | takes-a-value |  |
| `--strict-peer-deps, --no-strict-peer-deps` | no | harmless |  |
| `--prefer-dedupe, --no-prefer-dedupe` | no | harmless |  |
| `--package-lock, --no-package-lock` | no | harmless |  |
| `--package-lock-only, --no-package-lock-only` | no | harmless |  |
| `--foreground-scripts, --no-foreground-scripts` | no | harmless |  |
| `--ignore-scripts, --no-ignore-scripts` | no | harmless |  |
| `--allow-git` | yes | takes-a-value | all/none/root |
| `--audit, --no-audit` | no | harmless |  |
| `--enjoy-by, --before` | yes | takes-a-value | Date |
| `--bin-links, --no-bin-links` | no | harmless |  |
| `--fund, --no-fund` | no | harmless |  |
| `--dry-run, --no-dry-run` | no | harmless |  |
| `--cpu` | yes | takes-a-value |  |
| `--os` | yes | takes-a-value |  |
| `--libc` | yes | takes-a-value |  |
| `-w, --workspace` | yes | changes-target |  |
| `--ws, --workspaces, --no-workspaces` | no | changes-target |  |
| `--iwr, --include-workspace-root, --no-include-workspace-root` | no | changes-target |  |
| `--install-links, --no-install-links` | no | harmless | file: deps packed instead of linked |
### npm 11.9.0: `npm ci` (aliases `clean-install, ic, install-clean, isntall-clean`), options listed in `--help`

| Option strings (from `--help` + definitions) | Takes value | Proposed class | Notes |
|---|---|---|---|
| `--install-strategy` | yes | takes-a-value |  |
| `--legacy-bundling, --no-legacy-bundling` | no | harmless |  |
| `--global-style, --no-global-style` | no | harmless |  |
| `--omit` | yes | takes-a-value |  |
| `--include` | yes | takes-a-value |  |
| `--strict-peer-deps, --no-strict-peer-deps` | no | harmless |  |
| `--foreground-scripts, --no-foreground-scripts` | no | harmless |  |
| `--ignore-scripts, --no-ignore-scripts` | no | harmless |  |
| `--allow-git` | yes | takes-a-value | all/none/root |
| `--audit, --no-audit` | no | harmless |  |
| `--bin-links, --no-bin-links` | no | harmless |  |
| `--fund, --no-fund` | no | harmless |  |
| `--dry-run, --no-dry-run` | no | harmless |  |
| `-w, --workspace` | yes | changes-target |  |
| `--ws, --workspaces, --no-workspaces` | no | changes-target |  |
| `--iwr, --include-workspace-root, --no-include-workspace-root` | no | changes-target |  |
| `--install-links, --no-install-links` | no | harmless | file: deps packed instead of linked |
### npm 11.9.0: `npm exec` (alias `x`; `npx`), options listed in `--help`

npx adds its own pre-parser (OT33): `-p` = `--package`, and `--shell` = `--script-shell` (forbidden). With `npm exec`, everything after the first positional or after `--` belongs to the executed command.

| Option strings (from `--help` + definitions) | Takes value | Proposed class | Notes |
|---|---|---|---|
| `--package` | yes | takes-a-value | npm exec: package-name input (npx -p maps here) |
| `-c, --call` | yes | forbidden | runs an arbitrary command string (npm exec / npx -c) |
| `-w, --workspace` | yes | changes-target |  |
| `--ws, --workspaces, --no-workspaces` | no | changes-target |  |
| `--iwr, --include-workspace-root, --no-include-workspace-root` | no | changes-target |  |
### npm 11.9.0: every config key (accepted on every verb, OT31)

"Takes value" follows the nopt type. Boolean-only types take no value, but still consume a following literal `true` or `false` (OT29). Types that include `null` also consume a following literal `null` (OT29). Shorthands come from the definitions; also note `-d`/`-dd`/`-ddd`/`-s`/`-q` (loglevel), `--local` (= `--no-global`), `-n`/`--no` (= `--no-yes`), `--porcelain` (= `--parseable`), `--readonly` (= `--read-only`), `--desc` (= `--description`), `--enjoy-by` (= `--before`) and `-h`/`-H`/`-?`/`--help` (= `--usage`).

| Option strings | nopt type | Takes value | Proposed class | Notes |
|---|---|---|---|---|
| `--_auth` | `null / String` | yes | takes-a-value |  |
| `--access` | `null / restricted / public` | yes | takes-a-value |  |
| `-a, --all, --no-all` | `Boolean` | no | harmless |  |
| `--allow-same-version, --no-allow-same-version` | `Boolean` | no | harmless |  |
| `--allow-git` | `all / none / root` | yes | takes-a-value | all/none/root |
| `--also` | `null / dev / development` | yes | takes-a-value (deprecated) |  |
| `--audit, --no-audit` | `Boolean` | no | harmless |  |
| `--audit-level` | `null / info / low / moderate / high / critical / none` | yes | takes-a-value |  |
| `--auth-type` | `legacy / web` | yes | takes-a-value |  |
| `--enjoy-by, --before` | `null / Date` | yes | takes-a-value | Date |
| `--bin-links, --no-bin-links` | `Boolean` | no | harmless |  |
| `--browser` | `null / Boolean / String` | optional (Boolean or value; next non-dash arg is consumed) | forbidden | executable; Boolean or String: optional value |
| `--bypass-2fa, --no-bypass-2fa` | `Boolean` | no | harmless |  |
| `--ca` | `null / String / Array` | yes | changes-package-source |  |
| `--cache` | `path` | yes | changes-package-source | a pre-seeded cache can serve packages under --offline |
| `--cache-max` | `Number` | yes | takes-a-value (deprecated) |  |
| `--cache-min` | `Number` | yes | takes-a-value (deprecated) |  |
| `--cafile` | `path` | yes | changes-package-source |  |
| `-c, --call` | `String` | yes | forbidden | runs an arbitrary command string (npm exec / npx -c) |
| `--cert` | `null / String` | yes | changes-package-source (deprecated) |  |
| `--cidr` | `null / String / Array` | yes | takes-a-value |  |
| `--color` | `always / Boolean` | optional (Boolean or `always`; only a following `always`/`true`/`false` is consumed, other words stay positionals, OT29) | takes-a-value | "always" or Boolean: optional value |
| `--commit-hooks, --no-commit-hooks` | `Boolean` | no | harmless |  |
| `--cpu` | `null / String` | yes | takes-a-value |  |
| `--depth` | `null / Number` | yes | takes-a-value |  |
| `--desc, --description, --no-description` | `Boolean` | no | harmless |  |
| `--dev, --no-dev` | `Boolean` | no | harmless (deprecated) |  |
| `--diff` | `String / Array` | yes | takes-a-value |  |
| `--diff-ignore-all-space, --no-diff-ignore-all-space` | `Boolean` | no | harmless |  |
| `--diff-name-only, --no-diff-name-only` | `Boolean` | no | harmless |  |
| `--diff-no-prefix, --no-diff-no-prefix` | `Boolean` | no | harmless |  |
| `--diff-dst-prefix` | `String` | yes | takes-a-value |  |
| `--diff-src-prefix` | `String` | yes | takes-a-value |  |
| `--diff-text, --no-diff-text` | `Boolean` | no | harmless |  |
| `--diff-unified` | `Number` | yes | takes-a-value |  |
| `--dry-run, --no-dry-run` | `Boolean` | no | harmless |  |
| `--editor` | `String` | yes | forbidden | executable |
| `--engine-strict, --no-engine-strict` | `Boolean` | no | harmless |  |
| `--expect-result-count` | `null / Number` | yes | takes-a-value |  |
| `--expect-results, --no-expect-results` | `null / Boolean` | no | harmless |  |
| `--expires` | `null / Number` | yes | takes-a-value |  |
| `--fetch-retries` | `Number` | yes | takes-a-value |  |
| `--fetch-retry-factor` | `Number` | yes | takes-a-value |  |
| `--fetch-retry-maxtimeout` | `Number` | yes | takes-a-value |  |
| `--fetch-retry-mintimeout` | `Number` | yes | takes-a-value |  |
| `--fetch-timeout` | `Number` | yes | takes-a-value |  |
| `-f, --force, --no-force` | `Boolean` | no | harmless |  |
| `--foreground-scripts, --no-foreground-scripts` | `Boolean` | no | harmless |  |
| `--format-package-lock, --no-format-package-lock` | `Boolean` | no | harmless |  |
| `--fund, --no-fund` | `Boolean` | no | harmless |  |
| `--git` | `String` | yes | forbidden | git executable to run |
| `--git-tag-version, --no-git-tag-version` | `Boolean` | no | harmless |  |
| `-g, --global, --no-global` | `Boolean` | no | changes-target |  |
| `--globalconfig` | `path` | yes | changes-package-source | config file |
| `--global-style, --no-global-style` | `Boolean` | no | harmless (deprecated) |  |
| `--heading` | `String` | yes | takes-a-value |  |
| `--https-proxy` | `null / url` | yes | changes-package-source |  |
| `--if-present, --no-if-present` | `Boolean` | no | harmless |  |
| `--ignore-scripts, --no-ignore-scripts` | `Boolean` | no | harmless |  |
| `--include` | `Array / prod / dev / optional / peer` | yes | takes-a-value |  |
| `--include-staged, --no-include-staged` | `Boolean` | no | harmless |  |
| `--iwr, --include-workspace-root, --no-include-workspace-root` | `Boolean` | no | changes-target |  |
| `--init-author-email` | `String` | yes | takes-a-value |  |
| `--init-author-name` | `String` | yes | takes-a-value |  |
| `--init-author-url` | ` / url` | yes | takes-a-value |  |
| `--init-license` | `String` | yes | takes-a-value |  |
| `--init-module` | `path` | yes | takes-a-value |  |
| `--init-type` | `String` | yes | takes-a-value |  |
| `--init-version` | `semver` | yes | takes-a-value |  |
| `--init-private, --no-init-private` | `Boolean` | no | harmless |  |
| `--init.author.email` | `String` | yes | takes-a-value (deprecated) |  |
| `--init.author.name` | `String` | yes | takes-a-value (deprecated) |  |
| `--init.author.url` | ` / url` | yes | takes-a-value (deprecated) |  |
| `--init.license` | `String` | yes | takes-a-value (deprecated) |  |
| `--init.module` | `path` | yes | takes-a-value (deprecated) |  |
| `--init.version` | `semver` | yes | takes-a-value (deprecated) |  |
| `--install-links, --no-install-links` | `Boolean` | no | harmless | file: deps packed instead of linked |
| `--install-strategy` | `hoisted / nested / shallow / linked` | yes | takes-a-value |  |
| `--json, --no-json` | `Boolean` | no | harmless |  |
| `--key` | `null / String` | yes | changes-package-source (deprecated) |  |
| `--legacy-bundling, --no-legacy-bundling` | `Boolean` | no | harmless (deprecated) |  |
| `--legacy-peer-deps, --no-legacy-peer-deps` | `Boolean` | no | harmless |  |
| `--libc` | `null / String` | yes | takes-a-value |  |
| `--link, --no-link` | `Boolean` | no | harmless |  |
| `--local-address` | `null / <this host's interface IP addresses: redacted by slopguard-verification>` | yes | takes-a-value | enum of this host's IPs (redacted in fixture) |
| `-L, --location` | `global / user / project` | yes | changes-target |  |
| `--lockfile-version` | `null / 1 / 2 / 3 / 1 / 2 / 3` | yes | takes-a-value |  |
| `--loglevel` | `silent / error / warn / notice / http / info / verbose / silly` | yes | takes-a-value | -d/-dd/-ddd/-s/-q/--silent/--quiet/--verbose map here |
| `--logs-dir` | `null / path` | yes | takes-a-value |  |
| `--logs-max` | `Number` | yes | takes-a-value |  |
| `-l, --long, --no-long` | `Boolean` | no | harmless |  |
| `--name` | `null / String` | yes | takes-a-value |  |
| `--maxsockets` | `Number` | yes | takes-a-value |  |
| `-m, --message` | `String` | yes | takes-a-value |  |
| `--node-gyp` | `path` | yes | forbidden | node-gyp executable path |
| `--node-options` | `null / String` | yes | forbidden | NODE_OPTIONS for scripts |
| `--noproxy` | `String / Array` | yes | changes-package-source |  |
| `--offline, --no-offline` | `Boolean` | no | harmless |  |
| `--omit` | `Array / dev / optional / peer` | yes | takes-a-value |  |
| `--omit-lockfile-registry-resolved, --no-omit-lockfile-registry-resolved` | `Boolean` | no | harmless |  |
| `--only` | `null / prod / production` | yes | takes-a-value (deprecated) |  |
| `--orgs` | `null / String / Array` | yes | takes-a-value |  |
| `--optional, --no-optional` | `null / Boolean` | no | harmless (deprecated) |  |
| `--os` | `null / String` | yes | takes-a-value |  |
| `--otp` | `null / String` | yes | takes-a-value |  |
| `--package` | `String / Array` | yes | takes-a-value | npm exec: package-name input (npx -p maps here) |
| `--package-lock, --no-package-lock` | `Boolean` | no | harmless |  |
| `--package-lock-only, --no-package-lock-only` | `Boolean` | no | harmless |  |
| `--pack-destination` | `String` | yes | changes-target |  |
| `--packages` | `null / String / Array` | yes | takes-a-value |  |
| `--porcelain, -p, --parseable, --no-parseable` | `Boolean` | no | harmless |  |
| `--prefer-dedupe, --no-prefer-dedupe` | `Boolean` | no | harmless |  |
| `--prefer-offline, --no-prefer-offline` | `Boolean` | no | harmless |  |
| `--prefer-online, --no-prefer-online` | `Boolean` | no | harmless |  |
| `-C, --prefix` | `path` | yes | changes-target |  |
| `--preid` | `String` | yes | takes-a-value |  |
| `--production, --no-production` | `null / Boolean` | no | harmless (deprecated) |  |
| `--progress, --no-progress` | `Boolean` | no | harmless |  |
| `--provenance, --no-provenance` | `Boolean` | no | harmless |  |
| `--provenance-file` | `path` | yes | takes-a-value |  |
| `--proxy` | `null / False / url` | yes | changes-package-source |  |
| `--readonly, --read-only, --no-read-only` | `Boolean` | no | harmless |  |
| `--rebuild-bundle, --no-rebuild-bundle` | `Boolean` | no | harmless |  |
| `--reg, --registry` | `url` | yes | changes-package-source | shorthand --reg; -registry=URL also works (probed); scoped --@scope:registry=URL accepted (probed) |
| `--replace-registry-host` | `npmjs / never / always / String` | yes | changes-package-source |  |
| `-S, --save, --no-save` | `Boolean` | no | harmless |  |
| `-B, --save-bundle, --no-save-bundle` | `Boolean` | no | harmless |  |
| `-D, --save-dev, --no-save-dev` | `Boolean` | no | harmless |  |
| `-E, --save-exact, --no-save-exact` | `Boolean` | no | harmless |  |
| `-O, --save-optional, --no-save-optional` | `Boolean` | no | harmless |  |
| `--save-peer, --no-save-peer` | `Boolean` | no | harmless |  |
| `--save-prefix` | `String` | yes | takes-a-value |  |
| `-P, --save-prod, --no-save-prod` | `Boolean` | no | harmless |  |
| `--sbom-format` | `cyclonedx / spdx` | yes | takes-a-value |  |
| `--sbom-type` | `library / application / framework` | yes | takes-a-value |  |
| `--scope` | `String` | yes | changes-package-source | combined with @scope:registry config |
| `--scopes` | `null / String / Array` | yes | takes-a-value |  |
| `--packages-all, --no-packages-all` | `Boolean` | no | harmless |  |
| `--packages-and-scopes-permission` | `null / read-only / read-write / no-access` | yes | takes-a-value |  |
| `--orgs-permission` | `null / read-only / read-write / no-access` | yes | takes-a-value |  |
| `--password` | `null / String` | yes | takes-a-value |  |
| `--token-description` | `null / String` | yes | takes-a-value |  |
| `--script-shell` | `null / String` | yes | forbidden | shell for exec/run/init; npx --shell maps here (npx-cli.js:78-79) |
| `--searchexclude` | `String` | yes | takes-a-value |  |
| `--searchlimit` | `Number` | yes | takes-a-value |  |
| `--searchopts` | `String` | yes | takes-a-value |  |
| `--searchstaleness` | `Number` | yes | takes-a-value |  |
| `--shell` | `String` | yes | forbidden | shell for npm explore (config.md); NOT the npx --shell target |
| `--shrinkwrap, --no-shrinkwrap` | `Boolean` | no | harmless (deprecated) |  |
| `--sign-git-commit, --no-sign-git-commit` | `Boolean` | no | harmless |  |
| `--sign-git-tag, --no-sign-git-tag` | `Boolean` | no | harmless |  |
| `--strict-peer-deps, --no-strict-peer-deps` | `Boolean` | no | harmless |  |
| `--strict-ssl, --no-strict-ssl` | `Boolean` | no | changes-package-source | only when the value is false (round 1 re-check, BO2) |
| `--tag` | `String` | yes | takes-a-value |  |
| `--tag-version-prefix` | `String` | yes | takes-a-value |  |
| `--timing, --no-timing` | `Boolean` | no | harmless |  |
| `--umask` | `Umask` | yes | takes-a-value |  |
| `--unicode, --no-unicode` | `Boolean` | no | harmless |  |
| `--update-notifier, --no-update-notifier` | `Boolean` | no | harmless |  |
| `--help, -?, -H, -h, --usage, --no-usage` | `Boolean` | no | harmless | -h, -H, -? , --help |
| `--user-agent` | `String` | yes | takes-a-value |  |
| `--userconfig` | `path` | yes | changes-package-source | config file |
| `-v, --version, --no-version` | `Boolean` | no | harmless |  |
| `--versions, --no-versions` | `Boolean` | no | harmless |  |
| `--viewer` | `String` | yes | forbidden | executable for npm help |
| `--which` | `null / Number` | yes | takes-a-value |  |
| `-w, --workspace` | `String / Array` | yes | changes-target |  |
| `--ws, --workspaces, --no-workspaces` | `null / Boolean` | no | changes-target |  |
| `--workspaces-update, --no-workspaces-update` | `Boolean` | no | harmless |  |
| `-y, --yes, --no-yes` | `null / Boolean` | no | harmless | npx prompt; -y; --no / -n = --no-yes |
### Yarn Classic (1.x), docs only: UNVERIFIED (OT36)

| Verb | Option | Takes value | Proposed class | Notes |
|---|---|---|---|---|
| add | `-D, --dev` | no | harmless | |
| add | `-P, --peer` | no | harmless | |
| add | `-O, --optional` | no | harmless | |
| add | `-E, --exact` | no | harmless | |
| add | `-T, --tilde` | no | harmless | |
| add | `-W, --ignore-workspace-root-check` | no | changes-target | installs at the workspace root |
| add | `--audit` | no | harmless | |
| add | positional specs `name`, `name@ver`, `name@tag`, `file:...`, `link:...`, git URL `#ref`, `https://...tgz`, `alias@npm:pkg` | n/a | package-name input | from the docs list |
| install | `--check-files`, `--flat`, `--force`, `--har`, `--ignore-scripts`, `--no-lockfile`, `--pure-lockfile`, `--focus`, `--frozen-lockfile`, `--silent`, `--ignore-engines`, `--ignore-optional`, `--offline`, `--non-interactive`, `--update-checksums`, `--audit`, `--no-bin-links`, `--link-duplicates`, `--verbose` | no | harmless | |
| install | `--modules-folder <path>` | yes | changes-target | |
| install | `--production[=true\|false]`, alias `--prod` | optional (`=` form) | harmless | |
| global | `yarn global <add/bin/list/remove/upgrade> [--prefix]` | `--prefix`: yes (example `--prefix /usr/local`) | changes-target | `global` must come right after `yarn`; `yarn add global pkg` adds `global` and `pkg` locally (docs) |

### Yarn Berry (2+), docs only: UNVERIFIED (OT37)

`#0` in the docs heading marks a value.

| Verb | Option | Takes value | Proposed class | Notes |
|---|---|---|---|---|
| add | `--json` | no | harmless | |
| add | `-F, --fixed` | no | harmless | |
| add | `-E, --exact` / `-T, --tilde` / `-C, --caret` | no | harmless | `-C` here is not npm's `--prefix` |
| add | `-D, --dev` / `-P, --peer` / `-O, --optional` / `--prefer-dev` | no | harmless | |
| add | `-i, --interactive` | no | harmless | |
| add | `--cached` | no | harmless | |
| add | `--no-time-gate` | no | changes-package-source (proposal) | disables the minimum release age check |
| add | `--mode #0` | yes (`skip-build`, `update-lockfile`) | takes-a-value | |
| add | positional specs incl. `name@https://github.com/...`, `name@github:o/r`, `name@o/r#branch`, `name@file:...tgz` | n/a | package-name input | protocols list: https://yarnpkg.com/protocols (not fetched) |
| install | `--json`, `--immutable`, `--immutable-cache`, `--refresh-lockfile`, `--check-cache`, `--check-resolutions`, `--inline-builds` | no | harmless | `--frozen-lockfile` is a documented alias of `--immutable` |
| install | `--mode #0` | yes | takes-a-value | |
| dlx | `-p, --package #0` | yes | takes-a-value | package-name input; repeatable |
| dlx | `-q, --quiet` | no | harmless | |
| dlx | `<command> ...` | n/a | package-name input | the first positional is the package/binary to download and run |

### pnpm (v12 docs), docs only: UNVERIFIED (OT38)

The pnpm docs headings show a metavar for most value options. `--registry` and `--allow-build` show none, but the docs examples use `--registry=URL` and `--allow-build=name`.

| Verb | Option | Takes value | Proposed class | Notes |
|---|---|---|---|---|
| add | `--save-prod, -P, -p` / `--save-dev, -D, -d` / `--save-optional, -O, -o` / `--save-exact, -E, -e` | no | harmless | lower-case variants documented |
| add | `--save-build`, `--save-tool`, `--save-peer`, `--save-types`, `--tilde`, `--save-catalog`, `--config`, `--ignore-workspace-root-check`, `--workspace`, `--lockfile-only`, `--force`, `--prod/--production`, `--dev`, `--[no-]optional`, `--[no-]auto-dedupe`, `--ignore-scripts`, `--ignore-pnpmfile` | no | harmless | `--config` is a flag here ("save to configDependencies"); the pnx page also mentions a `--config.<key>` form |
| add | `--save-prefix <prefix>`, `--save-catalog-name <catalog_name>`, `--minimum-release-age <minutes>`, `--minimum-release-age-exclude <package-spec>`, `--cpu=<name>`, `--os=<name>`, `--libc=<name>` | yes | takes-a-value | |
| add | `--global, -g` | no | changes-target | |
| add | `--lockfile-dir <dir>` | yes | changes-target | |
| add | `--filter <package_selector>` | yes | changes-target | |
| add | `-w` (`--workspace-root`, from text) | no | changes-target | |
| add | `--registry` | yes (example `--registry=https://...`) | changes-package-source | |
| add | `--allow-build` | yes (`=name`, comma list, `!name` denies) | forbidden (proposal) | allows named packages' lifecycle scripts and records it in `pnpm-workspace.yaml` |
| add | positional `npm:`, `jsr:`, `workspace:`, `crate:`, `pypi:`, `pkg:npm/`, `pkg:cargo/`, `pkg:pypi/` selectors; `alias@npm:pkg`; package managers / runtimes (`yarn@4`, `node@22`, `rust@...`) | n/a | package-name input | non-npm ecosystems are reachable through pnpm |
| install (alias `i`) | `--prod, -P` / `--dev, -D` / `--no-optional` / `--optional` / `--no-runtime` / `--ignore-workspace` / `--force` / `--offline` / `--no-offline` / `--prefer-offline` / `--no-prefer-offline` / `--no-lockfile` / `--lockfile-only` / `--dry-run` / `--fix-lockfile` / `--frozen-lockfile` / `--no-frozen-lockfile` / `--prefer-frozen-lockfile` / `--ignore-manifest-check` / `--auto-dedupe` / `--merge-git-branch-lockfiles` / `--shamefully-hoist` / `--ignore-scripts` / `--no-ignore-scripts` / `--ignore-pnpmfile` / `--frozen-store` | no | harmless | `-P` means `--prod` here, `--save-prod` in add |
| install | `--update-checksums`, `--trust-lockfile` | no | changes-package-source (proposal) | re-record registry integrity / skip lockfile policy verification |
| install | `--lockfile-dir <dir>`, `--filter <package_selector>` | yes | changes-target | |
| install | `--minimum-release-age <minutes>`, `--minimum-release-age-exclude <package-spec>`, `--merge-git-branch-lockfiles-branch-pattern <glob>`, `--reporter=<name>`, `--node-linker <linker>`, `--network-concurrency <number>`, `--fetch-timeout <ms>`, `--fetch-warn-timeout-ms <ms>`, `--fetch-min-speed-ki-bps <number>`, `--user-agent <string>`, `--cpu=<name>`, `--os=<name>`, `--libc=<name>` | yes | takes-a-value | |
| install | `--pnpr-server <url>` | yes | changes-package-source | |
| install | `--allow-build` | yes | forbidden (proposal) | as in add |
| dlx (`pnx`, `pnpx`) | `--package <name>` | yes | takes-a-value | package-name input; repeatable; `rust@`, `crate:`, `pkg:cargo/` supported |
| dlx | `--allow-build` | yes | forbidden (proposal) | |
| dlx | `--shell-mode, -c` | no (the command is positional) | forbidden | runs the command in `/bin/sh` / `cmd.exe` |
| dlx | `--minimum-release-age <minutes>`, `--minimum-release-age-exclude <package-spec>`, `--cpu`, `--os`, `--libc` | yes | takes-a-value | comma lists allowed |
| dlx | `--silent, -s` | no | harmless | |

## Decisions taken in code (R1, 2026-12-17)

The proposal above is implemented in `packages/slopguard/src/slopguard/adapters/commands/tables/`
and checked by `tests/unit/test_option_tables.py` (fixture and live `--help` diffs). Where the
code departs from the proposal, or settles an open call:

| Topic | Decision | Why |
|---|---|---|
| pip table | `--help` of 25.3 and 26.3.1 plus every name in `pip-25.3_install_parser_options.json` (OT7), so `--pypi-url`, `--source-dir` and the other hidden aliases are classified, and prefixes are expanded against the same names pip has (`--no-dep` is ambiguous, as in pip). | OT1, OT2, OT7 |
| pip `-r=FILE` | Read as the file `=FILE` (optparse); uv's `-r=FILE` is `FILE` (clap). | OT6, OT20 |
| pip `--python` | takes-a-value (it re-runs pip under that interpreter; the packages named are still checked). Superseded: forbidden since the bypass review round 1 (BR3 below). | open call |
| uv table | `--help` plus the hidden options and aliases of the source scan (OT18, OT23); `--trusted-host` is a source, `--requirement`/`--constraint` read files. Names in the scan that uv lacks are harmless because uv has no abbreviations (OT16). | OT16-OT23 |
| npm table | Every config key, its `--no-` form and every shorthand from `npm-11.9.0_config-definitions.json`, on every verb (OT28, OT31). Values follow nopt's type: `String` options leave a following `-x`/`--x` alone; flags take a following `true`/`false` (and `null` or an enum word when the type allows). | OT27-OT31 |
| npm prefixes | Refused (exit 3) even with `--slopguard-allow-unknown`, for npm, pnpm and yarn; the user writes the option in full. Modelling nopt's abbreviation table exactly is not worth the risk of a mismatch. | OT24, OT25 |
| npm classes | As proposed, except: `--cache` only takes a value (names are still checked against the registry); options that name a local executable (`--git`, `--script-shell`, `--node-gyp`, `--editor`, `--browser`, `--viewer`, `--shell`) only take a value. `--call` and `--node-options` are forbidden. | ADR 0008 amendment 1 |
| npx | `-p` is `--package` (a package to check), `--shell` takes any next word, `--no-install` is a flag; an unknown option before the package is forbidden (it may swallow the package name). | OT33 |
| pnpm `--allow-build`, `--trust-lockfile`, yarn `--no-time-gate` | Not in the tables yet (docs-only tools); they are unknown options and stop the install. | open call, OT36-OT40 |
| `pnx` | Not wrapped yet: the harness shim maps one program name per dialect. Recorded in DEFERRED.md. | OT39 |

## Bypass review round 1, re-check: npm options (2026-12-17)

Facts behind two npm option fixes of the round 1 re-check. Probes: offline npm 11.9.0 runs with
fake names, `fixtures/resolvers/npm-11.9.0_bypass_round1b_probes.txt` (L3). Paths relative to
`C:/Program Files/nodejs/node_modules/npm/node_modules/`.

| ID | Claim | Verdict | Notes |
|---|---|---|---|
| BO1 | nopt splits `--name=value` into `--name` and `value` before reading it (`nopt-lib.js:279-286`); a `Boolean` option then takes the next argument only if it is `true` or `false` (`:367-375`), a type list also its listed words, `null` or a number (`:377-399`). Anything else stays an argument of its own: `npm install --strict-ssl=zz-slopguard-probe-flagval` and `--save=zz-slopguard-probe-saveval` ask the registry for those packages, `--strict-ssl=0` for package `0` | **VERIFIED** | source and probe L3 (ENOTCACHED names the package). The same holds before the verb and for npx (`bin/npx-cli.js:66-120` passes `--x=v` on whole) |
| BO2 | `strict-ssl` is `Boolean`, default `true` (`@npmcli/config/lib/definitions/definitions.js:2151-2153`): `--strict-ssl`, `--strict-ssl true`, `--strict-ssl=true`, `--no-strict-ssl=false` and `--no-strict-ssl false` leave it true; `--strict-ssl false`, `--strict-ssl=false` and `--no-strict-ssl` make it false | **VERIFIED** | probe L3 (`npm config get strict-ssl`) |

Decisions taken in code (ADR 0008 amendment 3, re-check):

| Topic | Decision | Why |
|---|---|---|
| `--flag=value` (npm, npx) | Before the npm tables read the argument list, a known flag written `--flag=value` (or `-flag=value`, `-x=value`) is split as nopt splits it unless the flag takes that value (`true`, `false`, or its listed words). The value is then read as the package, option or verb it is to npm. | BO1 (found while fixing `--strict-ssl`) |
| `--strict-ssl` | A package-source change only when it leaves `strict-ssl` false; `true` (or no value) is npm's default and changes nothing, so resolver mode runs. The option engine now keeps a flag's `true`/`false` value for nopt tables. `--global=false` / `-g false` therefore no longer count as a global install (the project is read). | BO2 |

## Bypass review round 1 (pip and uv, 2026-12-17)

Facts behind the fixes for findings R1-r1-2, R1-r1-3, R1-r1-5 (pip half), R1-r1-6 and R2-r1-6.
Probes were offline, with fake `zz-slopguard-probe-*` names only, in new temp dirs.

| ID | Claim | Verdict | Source |
|---|---|---|---|
| BR1 | pip reads every `-r` file as a requirements file whatever its name: `-r yarn.lock`, `-r pnpm-lock.yaml` and `-r uv.lock` (with `--requirement="more.txt"`, valid TOML too) install the names and follow the option lines in them | **VERIFIED** | review probe `probe_pip_r.txt` (pip 25.3, `--dry-run --no-index`); `req_file.py:145` `parse_requirements` has no name dispatch |
| BR2 | uv 0.13.16 picks the format of a `-r` file by its name: `pyproject.toml` is read as a project (`... -proj depends on ...`), any other `*.toml` as PEP 751 (`pylock.toml`; `x.pyproject.toml` is "not a valid PEP 751 filename"), `*.py` as a PEP 723 script, `setup.cfg` as a setup project, `environment.yml` is refused; every other name (`yarn.lock`, `pnpm-lock.yaml`, `uv.lock`, `package.json`, `yarn.lock.txt`) is read as requirements | **VERIFIED** | probe 2026-12-17: `uv pip install --dry-run --offline --no-index --no-config --python C:/Python314/python.exe -r <file>` |
| BR3 | `pip --python X` re-runs pip under interpreter X; the main parser is a `ConfigOptionParser` named `global`, so `PIP_PYTHON` and `python =` under `[global]` in a pip config file do the same; the child reads `<sys.prefix>/pip.ini` (`pip.conf`) as site config | **VERIFIED** | `cli/main_parser.py:20-28, 69-100`, `cli/parser.py:181-219`, `configuration.py:75, 84`; review probe `probe_pip_python.txt` |
| BR4 | pip `--proxy` and `--cert` ("If provided, overrides the default" CA bundle) apply to every fetch, including the build environment; `--client-cert` presents a client certificate | **VERIFIED** | `pip-26.3.1_pip-install--help.txt:275-292`; review verification of R1-r1-5 (`build_env.py` forwards proxy and cert) |
| BR5 | pip passes every `--build-constraint FILE` to the build-environment pip as `--constraint FILE`, whose option lines (`--index-url`, `--find-links`) steer where build backends come from | **VERIFIED** | `build_env.py:218-224`; review probe `probe_build_constraint.txt` |
| BR6 | A direct reference in a pip constraints file (`name @ URL`) is a candidate source: pip builds explicit candidates from constraint links | **VERIFIED** | `resolution/resolvelib/base.py:26-60` (`Constraint.links`), `resolution/resolvelib/factory.py:368-383` |
| BR7 | `uv pip install` reads `-b/--build-constraints` (`UV_BUILD_CONSTRAINT`) and `-c/--constraints` (`UV_CONSTRAINT`) files; `--cert <FILE>` is "Path to a PEM-encoded CA certificate bundle" | **VERIFIED** | `uv-0.13.16_uv-pip-install--help.txt:18-33` |
| BR8 | `uv pip compile` accepts `-c/--constraints`, `--prerelease`, `--prerelease-package`, hidden `--pre`, `--resolution`, `--exclude-newer`, `--exclude-newer-package`, `--python-version` and `--python-platform`, as `uv pip install` and `uv add` do | **VERIFIED** | `uv-0.13.16_cli-source-options.json` (`PipCompileArgs`), `uv-0.13.16_uv-pip-compile--help.txt:16-195` |

Decisions taken in code (ADR 0008 amendment 3):

| Topic | Decision | Why |
|---|---|---|
| pip `-r` | Every `-r` file is read with the requirements-file parser, whatever its name. Name-based parser choice stays for implicit project files and `--group` (pip requires the name `pyproject.toml` for a group path, `cmdoptions.py:803-807`). | BR1, R1-r1-2 |
| uv `-r` | As uv does: `pyproject.toml` with the pyproject parser; other `.toml`, `.py`, `setup.cfg`, `environment.yml` have no parser here, so they are unchecked (exit 3); every other name with the requirements-file parser. | BR2 |
| pip `--python` | forbidden (exit 3); `PIP_PYTHON` and a `python` key in a pip config file are unchecked (exit 3). | BR3, R1-r1-3 |
| uv `--python` | Unchanged (changes-target, no issue): uv's configuration is found from the project directory, the user and the system, not from the target environment, as far as its docs say; no source was read to prove that uv reads nothing per environment. | R1-r1-3, left open |
| pip `--proxy`, `--cert`, `--client-cert`; uv `--cert` | changes-package-source (a warning, blocked with `--strict`; resolution skipped). `PIP_PROXY`, `PIP_CERT`, `PIP_CLIENT_CERT`, `PIP_TRUSTED_HOST` and the `proxy`, `cert`, `client-cert` keys in pip config files (and in `pip config list`) likewise. | BR4, R1-r1-5 |
| pip `--build-constraint`, uv `-b` | Read like `-c`: the file must exist; option lines and direct references are unchecked (exit 3). They are not passed to the resolver (they constrain build dependencies only). `PIP_BUILD_CONSTRAINT`, a `build-constraint` config key, `UV_BUILD_CONSTRAINT` and `UV_CONSTRAINT` are unchecked. | BR5, BR7, R1-r1-6 |
| `--no-binary` (pip, uv pip install), uv add `--no-binary` / `--no-binary-package` | Unchecked (exit 3) unless the value is `:none:`: pip would build sdists and fetch their build backends, which resolver mode never sees. Making only the named packages unresolved would miss dependencies built under `:all:`, so the whole install stops. `PIP_NO_BINARY` and a `no-binary` config key likewise. `--no-build-isolation` is left alone: it fetches nothing more. | R2-r1-6 |
| Resolution options | Role `resolution`, passed on to the resolver as `--name=value`: pip `--pre`, `--platform`, `--python-version`, `--implementation`, `--abi`, `--ignore-requires-python`, `--all-releases`, `--only-final`, `--uploaded-prior-to`; uv `--pre` (passed as is: `uv pip compile` accepts it, BR8), `--prerelease`, `--prerelease-package`, `--resolution`, `--exclude-newer`, `--exclude-newer-package`, `--python-version`, `--python-platform`. `-c` files go on as `--constraint=`/`--constraints=` with an absolute path. | BR8, R2-r1-6 |

## Bypass review round 1, re-check (pip and uv, 2026-12-17)

An independent re-check of the round-1 fixes found uv inputs still read differently from uv.
Probes were offline, with fake `zz-slopguard-probe-*` names and metadata-only wheels, in new temp
dirs; script and output: `fixtures/resolvers/uv-0.13.16_bypass_round1b_probes.txt`. Nothing was
installed (`uv pip install --dry-run`; `uv add --no-sync`).

| ID | Claim | Verdict | Source |
|---|---|---|---|
| BR9 | uv 0.13.16 reads a `-r` file ending in `.py` or `.pyw`, in any case (`s.pyw`, `s.PYW`, `s.Py`), as a PEP 723 script: the `# /// script` block's dependencies are installed and the other lines ignored. `.pyi`, `.pyz`, `.ipynb`, `.pyx`, `foo.cfg`, `environment.yaml`, and `setup.CFG` / `Environment.yml` (the special names compare case-sensitively) are read as requirements files | **VERIFIED** | probes `-r s.pyw` ... `-r x.pyx`; `uv help pip install` / `uv help add` (same fixture) list `requirements.txt`, "`.py` files with inline metadata", `pylock.toml`, `pyproject.toml`, `setup.py`, `setup.cfg`: `.pyw` is not documented, only probed |
| BR10 | `uv pip install` applies `uv.toml` (top level and `[pip]`) and `pyproject.toml` `[tool.uv]` / `[tool.uv.pip]` found from the working directory: `constraint-dependencies` and `override-dependencies` pin `pin==1.0` (+ `olddep`), `prerelease = "allow"` picks `3.0rc1` (+ `predep`), `resolution = "lowest"` picks 1.0, `no-binary = true` and `[pip] no-binary = [":all:"]` demand a source distribution, `dependency-metadata` adds a dependency the wheel never declared (`injected`) | **VERIFIED** | probes "uv.toml ...", "pyproject ..."; control without config resolves `pin==2.0` alone |
| BR11 | uv's settings reference lists, besides indexes: forced builds (`no-binary`, `no-binary-package`), resolution inputs (`constraint-dependencies`, `override-dependencies`, `exclude-dependencies`, `build-constraint-dependencies`, `extra-build-dependencies`, `dependency-metadata`, `sources`), strategies (`prerelease` default `"if-necessary"`, `prerelease-package`, `resolution` default `"highest"`, `exclude-newer`, `exclude-newer-package`, `fork-strategy` default `"requires-python"`, `index-strategy` default `"first-index"`), transport (`http-proxy`, `https-proxy`, `proxy-index`, `allow-insecure-host`, `tls-ca-store` `"system"`/`"bundled"`, `native-tls`, `system-certs`), `torch-backend`; `[pip]` adds `extra`, `all-extras`, `group`, `no-deps`, `only-binary`, `python`, `python-version`, `python-platform`, `prefix`, `target`, `system`, `universal`, hashes; `[pip]` has no constraint or override key | **VERIFIED** (documentation) | docs.astral.sh/uv/reference/settings/ (read 2026-12-17) |
| BR12 | `uv add` honours `UV_NO_BINARY` and `UV_NO_BINARY_PACKAGE`: with either set, adding a wheel-only package fails for want of a source distribution | **VERIFIED** | `uv-0.13.16_uv-add--help.txt:154-156`; probes "uv add --no-sync ... [UV_NO_BINARY=1]" and "[UV_NO_BINARY_PACKAGE=...]" |
| BR13 | `uv pip compile` itself reads `UV_PRERELEASE`, `UV_RESOLUTION`, `UV_FORK_STRATEGY`, `UV_INDEX_STRATEGY`, `UV_EXCLUDE_NEWER`, `UV_CONSTRAINT`, `UV_OVERRIDE`, `UV_EXCLUDE` and `UV_BUILD_CONSTRAINT`, and the resolver's child process inherits the environment (`--no-config` only drops files), so these reach the resolver as they reach the install; it lists no `UV_NO_BINARY` | **VERIFIED** | `uv-0.13.16_uv-pip-compile--help.txt:13-15, 122-152`; `adapters/resolvers/process.py` (`env=None` inherits) |
| BR14 | uv reads project configuration from the nearest `uv.toml` or `pyproject.toml` with a `[tool.uv]` table, from the working directory up (`uv.toml` wins in one directory), merged over user and then system configuration | **VERIFIED** (documentation) | docs.astral.sh/uv/concepts/configuration-files/ (read 2026-12-17) |

Decisions taken in code (ADR 0008 amendment 3, re-check):

| Topic | Decision | Why |
|---|---|---|
| uv `-r` by suffix | `.pyw` joins `.py` (any case) as a script with no parser here: unchecked (exit 3). Every other suffix stays a requirements file. The special names `setup.cfg` and `environment.yml` keep matching in any case, which also stops `setup.CFG` (uv: a requirements file): a fail-closed overreach, kept for simplicity. | BR9 |
| uv configuration: forward or refuse | Refuse. The resolver keeps `--no-config` in an empty directory; forwarding would mean re-implementing uv's precedence between project `uv.toml`, `[tool.uv]`, user and system files and `[pip]`, and some settings (`no-binary`, `dependency-metadata`, `sources`) have no safe resolver equivalent. | BR10 |
| uv settings, unchecked (exit 3) | At the top level and under `[pip]`: `no-binary`, `no-binary-package` (forced builds; the resolver runs `--no-build`), `constraint-dependencies`, `override-dependencies`, `exclude-dependencies` (a smaller graph can change other choices), `build-constraint-dependencies`, `extra-build-dependencies` (fetched build inputs), `dependency-metadata` (adds dependencies), `prerelease`, `prerelease-package`, `resolution`, `exclude-newer`, `exclude-newer-package`, `fork-strategy`, `index-strategy` (other versions, other dependencies, RS41); under `[pip]` also `python-version`, `python-platform` (the resolver resolves for this interpreter) and `group` (may name another pyproject.toml). `[tool.uv.sources]` entries with `git`, `url` or `path` (the fast parse would check the PyPI name instead), or a `sources` value that is not a table. Values equal to uv's default (`false`, empty, `":none:"`, `"if-necessary"`, `"highest"`, `"requires-python"`, `"first-index"`) change nothing and are allowed. Keys are compared after lower-casing and `_` → `-`. | BR10, BR11 |
| uv settings, sources (warning, `--strict` blocks, resolution skipped) | `http-proxy`, `https-proxy`, `proxy-index`, `allow-insecure-host`, `torch-backend` (top level and `[pip]`), as pip `--proxy` and `UV_TORCH_BACKEND` already are. | BR11, BR4 |
| uv settings, allowed | `no-build-isolation`, `no-build-isolation-package` (fetch nothing more, as amendment 3 decided for `--no-build-isolation`), `no-build`, `no-build-package`, `only-binary`, `no-sources`, `no-index`, `no-deps`, `extra`, `all-extras` (the pyproject parser already reads every extra and group), `config-settings`, `extra-build-variables` (only affect builds, and resolver mode leaves every package that needs a build unresolved), `upgrade`, `reinstall`, `python`, `prefix`, `target`, `system`, `tls-ca-store`, `native-tls`, `system-certs` (the machine's own trust store), cache, link, output, Python-download and publish settings, `environments`, `required-environments`, `conflicts`, `workspace`, `package`, `managed`, and `[tool.uv.sources]` entries with `index` or `workspace`. | BR11 |
| uv environment | `UV_NO_BINARY`, `UV_NO_BINARY_PACKAGE`: unchecked (exit 3) when set to anything, like `PIP_NO_BINARY`. `UV_PRERELEASE`, `UV_RESOLUTION`, `UV_FORK_STRATEGY`, `UV_INDEX_STRATEGY`, `UV_EXCLUDE_NEWER` and `UV_EXCLUDE` stay allowed: the resolver sees them. `UV_CONSTRAINT`, `UV_BUILD_CONSTRAINT` stay unchecked and `UV_OVERRIDE`, `UV_TORCH_BACKEND` sources, as before. | BR12, BR13 |

## Bypass review round 1, second re-check (2026-12-17)

An independent re-check of the re-check fixes found these still open; facts and decisions:

| ID | Claim | Status | Source |
|---|---|---|---|
| BR15 | `UV_WORKING_DIR` and `UV_PROJECT` are the environment forms of `--directory` and `--project`: uv changes directory, or discovers the project, before reading requirements files and configuration | **VERIFIED** | `uv-0.13.16_uv--help.txt:59-61`, `uv-0.13.16_uv-add--help.txt:198-200`, `uv-0.13.16_uv-pip-install--help.txt:227-229`; re-check probe (`UV_WORKING_DIR=other uv pip install -r requirements.txt` resolved `other/requirements.txt`) |
| BR16 | `--config-file` and `UV_CONFIG_FILE` name a `uv.toml` to use instead of the discovered ones; such a file can carry `dependency-metadata`, overrides or `no-binary` (BR10) | **VERIFIED** | `uv-0.13.16_uv--help.txt:62`, `fixtures/resolvers/uv_help_and_docs_excerpts.txt:138`; re-check probe (`--config-file evil.toml` with `[[dependency-metadata]]` added `zz-slopguard-probe-injected`) |
| BR17 | On POSIX uv also reads system configuration from `$XDG_CONFIG_DIRS/uv/uv.toml` (as well as `/etc/uv/uv.toml`); on Windows it does not read `XDG_CONFIG_DIRS` | **VERIFIED** (documentation; Windows by probe) | `fixtures/resolvers/uv_help_and_docs_excerpts.txt:126`; re-check probe on Windows |

Decisions taken in code (ADR 0008 amendment 3, second re-check):

| Topic | Decision | Why |
|---|---|---|
| `UV_WORKING_DIR`, `UV_PROJECT`, `UV_CONFIG_FILE` | Unchecked (exit 3) when set, like `--directory` / `--project` (another project) and `UV_CONSTRAINT`. `UV_CONFIG_FILE` was a source warning; it is now unchecked because the named file is never read here. | BR15, BR16 |
| `--config-file` | `value input`: unchecked (exit 3), for the same reason. | BR16 |
| System uv config | The scan reads `uv/uv.toml` under every `XDG_CONFIG_DIRS` entry (default `/etc/xdg`) on every platform; on Windows that can only add a fail-closed finding. | BR17 |

## R1 conformance check (2026-12-17)

A read-only check compared the option tables with the real tools and reported eight
disagreements; each was re-verified from source and with offline probes before the fix. npm
paths are relative to `C:/Program Files/nodejs/node_modules/npm/` (npm 11.9.0, nopt 9.0.0);
pip is 26.3.1 (`pip/_internal/`), uv 0.13.16. Probes ran in a new empty temp folder with an
empty `--userconfig`, a scratch `--cache`, `--offline` (npm also `--ignore-scripts`, installs
`--dry-run`), fake `zz-slopguard-probe-*` names; "fetched X" means npm's ENOTCACHED error named
X (and its registry URL). Nothing was installed. Regressions: `tests/unit/test_r1_conformance.py`.

| ID | Claim | Verdict | Source |
|---|---|---|---|
| R1C1 | npx removes `npm`, `node-arg`, `n` (options) and `always-spawn`, `ignore-existing`, `shell-auto-fallback` (switches), in any dash form: it deletes the option and, for a value option written without `=`, the next argument too; `-n` is not expanded to `--no-yes` there. `npx -n A B` runs B | **VERIFIED** | `bin/npx-cli.js:10-25, 88, 100-117`; probe: "npx: the --n argument has been removed.", then fetched B |
| R1C2 | nopt reads `--no-<key>` with the key's own type: `no` makes it take the Boolean branch, which takes `true`/`false`, then (type list only) a listed word, `null`, a number when the list has `Number` (not `--x`), or any word not matching `^-[^-]` when it has `String` (so `--x` and `--` too). A non-list type takes only `true`/`false` | **VERIFIED** | `node_modules/nopt/lib/nopt-lib.js:302-305, 338-344, 363-405`; probes: `npm exec --no-browser A B`, `--no-color always B`, `--no-yes null B` fetched B; `npm config get --no-browser zz-x color` printed only color (`zz-x` taken), `--no-color zz-x color` printed `zz-x=undefined`; `config get node-options --no-node-options=--require=./zz.js` gave `--require=./zz.js`; `config get package --no-package A` gave A; `config get location --no-location global` gave `global`; `config get depth --no-depth 3` gave 3 |
| R1C3 | npx pre-scans up to the first word it does not step over and puts `--` before it; it never steps over the word after a switch (a key whose type has `Boolean`, plus `no-install`, `quiet`, `q`, `version`, `v`, `help`, `h`), always steps over it for `package`, `p`, `cache`, `userconfig`, `call`, `c`, `shell` (and the removed value options), and otherwise steps over it unless it starts with `-`. Shorthands are expanded first and `-x=v` becomes the expansion plus `v`. nopt then reads the result as `npm exec`, and the first positional it sees runs. So `npx --browser A B` runs A (`--browser` takes the `--`; options after A are read again), `npx --no-browser A B` runs B, `npx --yes true B` and `npx -y=true B` run `true`, `npx --no-yes A B` runs A | **VERIFIED** | `bin/npx-cli.js:27-59, 64-123`; probes fetched A, B, `true`, `true`, A respectively; `npx --browser A --registry=https://example.invalid/zzreg/` fetched A from that registry |
| R1C4 | `pack-destination`, `scope` and `call` are `String`: nopt leaves a following `-x`/`--x` alone (the value is `""`). nopt splits `--name=value` into two arguments first, so `--tag=--registry=URL` also sets the registry | **VERIFIED** | `@npmcli/config/lib/definitions/definitions.js:398, 1553-1556, 1925`; `nopt-lib.js:279-287, 408-415`; probes: `npm install --pack-destination --registry=URL A` and `npm install --tag=--registry=URL A` fetched A from URL; `npm config get registry --tag=--registry=URL` gave URL |
| R1C5 | `--tag` sets pacote's `defaultTag`, which npm-pick-manifest prefers for every range it satisfies (transitive dependencies included); `--before` (`--enjoy-by`) keeps only versions published by that date. `npm install --package-lock-only` accepts both | **VERIFIED** | `definitions.js:245-261, 2164-2181`; `node_modules/npm-pick-manifest/lib/index.js:87-88, 118-131`; probe: `npm install --package-lock-only --tag=next --before=2020-01-01 -- A` in a scratch project fetched A (options accepted) |
| R1C6 | `package-lock=false` (`--no-package-lock`, `--package-lock false`, `--no-shrinkwrap`, ...) makes npm ignore `package-lock.json` and `npm-shrinkwrap.json`: arborist builds the ideal tree from a reset (empty) shrinkwrap. Under `--package-lock-only` npm turns `package-lock` back on, and `npm ci` always reads the lockfile | **VERIFIED** | `definitions.js:1518-1532, 2093-2106`; `@npmcli/arborist/lib/arborist/index.js:119`, `build-ideal-tree.js:289-294`; `lib/commands/ci.js:43`; probe: `npm config get package-lock --no-shrinkwrap` gave false |
| R1C7 | `uv add --extra X` enables X on every requirement it adds, those read from `-r` files included | **VERIFIED** | `uv-0.13.16_uv-add--help.txt:37-38`; probe: `uv add --offline --frozen A B --extra foo -r reqs.txt` (reqs.txt: C) wrote `A[foo]`, `B[foo]`, `C[foo]` to a scratch pyproject.toml; `uv add --frozen --extra bar -r reqs.txt` then wrote `C[bar,foo]` |
| R1C8 | pip `--use-deprecated legacy-resolver` (append; choices `legacy-resolver`, `legacy-certs`) makes pip use the legacy resolver, which can pick other versions; `pip install --dry-run --report -` accepts it | **VERIFIED** | `cli/cmdoptions.py:1326-1337`, `cli/req_command.py:220-225`; probe: `pip install --dry-run --report - --only-binary :all: --no-index --find-links <dir with a metadata-only wheel> --use-deprecated=legacy-resolver -- A` printed a report |
| R1C9 | `npm --save false install A` and `npm --color always install A` install A: nopt gives `false`/`always` to the flag before the verb | **VERIFIED** | `nopt-lib.js:367-382`; probes fetched A. slopguard's `options._stopping` rebuilt `Syntax` with its positional arguments shifted (`single_dash_long` into `short_equals_strip`, `flag_values` into `single_dash_long`), so the words read as the verb |
| R1C10 | pip 26.3.1 registers `--only-dependencies` as a hidden alias of `--only-deps`; `--only-dep` is then ambiguous (exit 2) | **VERIFIED** | `cli/cmdoptions.py:1028-1036`; `fixtures/option-tables/pip-26.3.1_install_parser_options.json` (generated like the 25.3 one: the parsers' registered option strings); probes: `pip install --dry-run --no-index --only-dependencies` accepted, `--only-dep` "ambiguous option: --only-dep (--only-dependencies, --only-deps?)" |
| R1C11 | `local-address`'s type lists this host's interface addresses, so `--no-local-address <one of them>` takes it and any other word stays an argument | **VERIFIED** | `definitions.js:1195-1197` (`getLocalAddresses()`) |

Decisions taken in code (ADR 0008 amendment 5):

| Topic | Decision | Why |
|---|---|---|
| npx | npx arguments are rewritten as `bin/npx-cli.js` does (`adapters/commands/npx.py`, data `SHORTHANDS`, `NPX_*` in `tables/npm.py`) and then read with the `npm exec` table; the separate npx table is gone. A removed option (`-n`, `--n`, `--npm`, `--node-arg`, `-n=x`, the removed switches) is forbidden. Unknown options before the package stay forbidden | R1C1, R1C3 |
| nopt word taking | Every `--key` with `Boolean` in a type list and every `--no-key` with a type list takes exactly what nopt gives it (`optional=` words, `+string`, `+number` in the table), checked against the config-definitions fixture by `test_npm_options_take_a_following_word_as_nopt_does`. `--browser` is now such a flag. The same rule decides whether `--name=value` is split | R1C2, R1C4 |
| `--no-key` that sets a value | `--no-node-options` and `--no-package` are forbidden (they set `node-options` and `package` to the next word); `--no-workspace` selects a workspace (unchecked, as `--workspace`); `--no-local-address` is forbidden (its words depend on the host); the source `--no-*` options stay sources | R1C2, R1C11 |
| `String` options | `--pack-destination`, `--scope`, `-c/--call` leave a following option alone (`nodash`); `--name=-x` of a `String` option is split, so `--tag=--registry=URL` is a source | R1C4 |
| `--tag`, `--before` | Role `resolution`: passed to the npm resolver as `--tag=v`, `--before=v` (`--enjoy-by` too) | R1C5 |
| `package-lock=false` | For `npm install`, `--package-lock=false` in any spelling makes the resolver delete `package-lock.json` and `npm-shrinkwrap.json` from its copy, as the real install ignores them. Settings that disagree (`--no-shrinkwrap --package-lock`) are unchecked (exit 3). `npm ci` is unaffected | R1C6 |
| uv add `--extra` | Role `extra`: added to the extras of each requirement on the command line, so the resolver gets `name[X]`; with `-r` files as well, unchecked (exit 3), because the files are read without it; a value that is not an extra name is unchecked | R1C7 |
| pip `--use-deprecated` | Role `resolution`, passed to the pip resolver as `--use-deprecated=<feature>` | R1C8 |
| options before the npm verb | `_stopping` uses `dataclasses.replace(syntax, stop_at_positional=True)` | R1C9 |
| pip `--only-dependencies` | A flag, alias of `--only-deps`; the pip install table now also equals the 26.3.1 parser dump | R1C10 |

## How an owner can close the UNVERIFIED items

Run each step in a **new empty temp dir**, never inside the repository.

- Yarn Classic: install yarn 1.22.x by your normal means, then:
  - `yarn --version`
  - `yarn add --help > yarn-<ver>_add--help.txt` and `yarn install --help`
  - Parser probes:
    - `yarn add --offline zz-slopguard-probe-404; echo $?`
    - `yarn add --offl zz-slopguard-probe-404; echo $?` (abbreviation)
    - `yarn add --zz-nope --offline zz-slopguard-probe-404; echo $?` (unknown option)
    - `yarn add --modules-folder=x --offline zz-slopguard-probe-404` (`=` form)
- Yarn Berry: `yarn set version` needs network. With a pre-installed Berry:
  - `yarn add --help`, `yarn install --help`, `yarn dlx --help`
  - `yarn add --dev --mode=update-lockfile zz-slopguard-probe-404` in a throwaway project with `enableNetwork: false`
  - `yarn add --dv zz-slopguard-probe-404` (abbreviation)
- pnpm: with an installed pnpm (any 12.x):
  - `pnpm --version`
  - `pnpm add --help`, `pnpm install --help`, `pnpm dlx --help`
  - `pnpm add --offline zz-slopguard-probe-404; echo $?`
  - `pnpm add --offl zz-slopguard-probe-404; echo $?`
  - `pnpm add --zz-nope --offline zz-slopguard-probe-404; echo $?`
  - `pnpm install --dry-run --offline --registry=https://example.invalid/`
- Save stdout, stderr and the exit code of each as `fixtures/option-tables/<tool>-<version>_*.txt`.
