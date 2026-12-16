# Installer command-line syntax and failure output verification

Checked: 2026-12-17. Docs were fetched with `curl -sS -m 20` (`User-Agent: slopguard-verification/0.1`). Error output was captured by running the locally present tools in **dry-run** mode against a nonexistent name (nothing installed): pip 25.3 (Python 3.14), npm 11.9.0 (Node 24.14.0). uv, yarn and pnpm are not installed locally and were not run.

## Sources

- pip install CLI (docs version **pip 26.3.1**): https://pip.pypa.io/en/stable/cli/pip_install/
- pip requirements file format: https://pip.pypa.io/en/stable/reference/requirements-file-format/
- pip VCS support: https://pip.pypa.io/en/stable/topics/vcs-support/
- Dependency specifiers (PEP 508 living spec): https://packaging.python.org/en/latest/specifications/dependency-specifiers/
- npm install: https://docs.npmjs.com/cli/v11/commands/npm-install (page labelled "Version 11.21.3 (Legacy)"). The current default, https://docs.npmjs.com/cli/commands/npm-install, redirects to `/cli/v12/...` "Version 12.2.3 (Latest)". The relevant lines (usage, aliases, save flags, spec forms) are **identical** between v11 and v12.
- npm package-spec: https://docs.npmjs.com/cli/v11/using-npm/package-spec
- npx / npm exec: https://docs.npmjs.com/cli/v11/commands/npx , https://docs.npmjs.com/cli/v11/commands/npm-exec
- uv CLI reference: https://docs.astral.sh/uv/reference/cli/ (`uv add`, `uv pip install`, `uv tool run`/`uvx`)
- Yarn (Berry) add: https://yarnpkg.com/cli/add ; Yarn Classic add: https://classic.yarnpkg.com/en/docs/cli/add
- pnpm add / install: https://pnpm.io/cli/add , https://pnpm.io/cli/install
- pip source (main): `src/pip/_internal/resolution/resolvelib/factory.py`, `src/pip/_internal/cli/base_command.py`, `src/pip/_internal/cli/status_codes.py`, `src/pip/_internal/utils/logging.py`, `src/pip/_internal/exceptions/__init__.py`
- npm source: `npm/cli` `lib/utils/error-message.js` (tags v10.9.2 ... v12.2.3), `lib/cli/exit-handler.js`, `lib/utils/display.js`; `npm/npm-registry-fetch` `lib/errors.js`

## pip (`pip install`, `python -m pip install`, `py -m pip install`)

Usage forms (docs):
```
python -m pip install [options] <requirement specifier> [package-index-options] ...
python -m pip install [options] -r <requirements file> [package-index-options] ...
python -m pip install [options] [-e] <vcs project url> ...
python -m pip install [options] [-e] <local project path> ...
python -m pip install [options] <archive url/path> ...
```

Options the shim must recognise (from the pip 26.3.1 option list):
- `-r, --requirement <file>`: requirements.txt **or `pylock.toml`** (experimental; extras via `pylock.toml[extras]`). Repeatable. Env `PIP_REQUIREMENT`.
- `-c, --constraint <file>` (repeatable; constrains versions but does not add packages); `--build-constraint <file>`.
- `--requirements-from-script <file>`: installs PEP 723 inline-metadata dependencies of a script (new; hides package names inside a `.py` file).
- `--group <[path:]group>`: dependency group from `pyproject.toml` / `pylock.toml` (hides names in pyproject).
- `-e, --editable <path/url>`: local path or VCS URL.
- `--no-deps`, `--only-deps`.
- `-i, --index-url <url>` (default `https://pypi.org/simple`, env `PIP_INDEX_URL`, `PIP_PYPI_URL`), `--extra-index-url <url>` (env `PIP_EXTRA_INDEX_URL`), `--no-index`, `-f, --find-links <url>`. Docs: "There is no priority in the locations that are searched" (dependency-confusion relevant).
- Options that take a value (the shim must skip the value when scanning for package args): `-t/--target`, `--platform`, `--python-version`, `--implementation`, `--abi`, `--root`, `--prefix`, `--src`, `--upgrade-strategy`, `-C/--config-settings`, `--progress-bar`, `--root-user-action`, `--report`, `--refresh-package`, `--uploaded-prior-to`, `--all-releases`, `--only-final`, `--no-binary`, `--only-binary`, plus the general options (`--proxy`, `--cert`, `--trusted-host`, `--log`, `--cache-dir`, ...; not individually re-verified here).
- Other flags: `--dry-run`, `--user`, `-U/--upgrade`, `--force-reinstall`, `-I/--ignore-installed`, `--pre`, `--prefer-binary`, `--require-hashes`, `--no-build-isolation`, `--break-system-packages`, `--report -`.
- Note `--uploaded-prior-to <datetime|P<n>D>` exists ("Only consider packages uploaded prior to the given value ... Only effective when using indexes that provide upload-time metadata").

Requirement specifier grammar (dependency-specifiers spec):
```
name_req      = name wsp* extras? wsp* versionspec? wsp* quoted_marker?
url_req       = name wsp* extras? wsp* urlspec (wsp+ quoted_marker?)?
extras        = '[' wsp* extras_list? wsp* ']'
urlspec       = '@' wsp* <URI_reference>
quoted_marker = ';' wsp* marker
version_cmp   = '<=' | '<' | '!=' | '===' | '==' | '>=' | '>' | '~='
```
- Examples: `requests [security,tests] >= 2.8.1, == 2.8.* ; python_version < "3.7"`; `pip @ https://github.com/pypa/pip/archive/1.3.1.zip#sha1=...`; `pywin32; sys_platform == "win32"`.
- A URL requirement needs whitespace before `;` (`url_req ... (wsp+ quoted_marker?)`).
- Extras: `SomePackage[PDF]`, `SomePackage[PDF,EPUB]`, `'.[PDF]'`, `SomePackage[PDF] @ git+https://...@main#subdirectory=subdir_path`.
- Version: `SomePackage==1.0.4`, `'SomePackage>=1.0.4'`.

VCS / direct URL (pip VCS docs):
- General form `ProjectName @ VCS_URL`, e.g. `MyProject @ git+https://git.example.com/MyProject`, `MyProject[extra] @ git+https://...`. Schemes: `git+`, `hg+`, `svn+`, `bzr+` (with `+https`, `+ssh`, `+file`, ...). Refs: `@<ref>`; `#subdirectory=<dir>`.
- A bare VCS URL without `Name @` is allowed (pip extension); no extras then, and the name is inferred.
- `#egg=<name>`: "Pip also supports an egg fragment to specify the 'project name'. This is a legacy feature and its use is discouraged in favour of the Direct URL form. The egg fragment MUST be a bare project name."
- Local paths / archives: `./downloads/SomePackage-1.0.4.tar.gz`, `'http://my.package.repo/SomePackage-1.0.4.zip'`, wheels `./downloads/numpy-1.9.2-cp34-none-win32.whl`, `-e .`, `-e path/to/project`.

Requirements file (requirements-file-format):
- Line forms: `[[--option]...]`, `<requirement specifier>`, `<archive url/path>`, `[-e] <local project path>`, `[-e] <vcs project url>`.
- Nested `-r other.txt`, `-c constraints.txt`. Allowed in-file global options: `-i/--index-url`, `--extra-index-url`, `--no-index`, `-c`, `-r`, `-e`, `-f/--find-links`, `--no-binary`, `--only-binary`, `--prefer-binary`, `--require-hashes`, `--no-require-hashes`, `--pre`, `--all-releases`, `--only-final`, `--trusted-host`, `--use-feature`. Per-requirement: `--config-settings`, `--hash`.
- Encoding UTF-8 unless a PEP 263 coding comment is present. A line ending in an unescaped `\` continues onto the next line. `#` at line start or after whitespace starts a comment, and comments are stripped after continuation processing.

### pip "not found" output (observed)

Command: `python -I -m pip install --dry-run --no-cache-dir --disable-pip-version-check --isolated slopguard-verify-nonexistent-zq9x` (pip 25.3)
- **exit code 1**, stdout empty, stderr:
```
ERROR: Could not find a version that satisfies the requirement slopguard-verify-nonexistent-zq9x (from versions: none)
ERROR: No matching distribution found for slopguard-verify-nonexistent-zq9x
```
- Source (pip main): `logger.critical("Could not find a %s that satisfies the requirement %s (from versions: %s)", version_type, req_disp, ", ".join(versions) or "none")`, where `version_type` is `"version"`, or `"final version"` when only final releases are allowed. Then `DistributionNotFound(f"No matching distribution found for {req_disp}")`. `DistributionNotFound` subclasses `InstallationError`, which `base_command.py` logs with `logger.critical` and returns `ERROR` (= 1 in `status_codes.py`). The `ERROR: ` prefix comes from `IndentingFormatter.get_message_start` for levels >= ERROR. `req_disp` may carry ` (from <parent>)` for transitive requirements. pip may also print "Ignored the following yanked versions: ..." / "Ignored the following versions that require a different python version: ..." first.
- When the project exists but no version matches, the list shows real versions, e.g. `(from versions: 0.1, 0.2)`. Match on the prefix, not on `none`.

## npm

`npm install [<package-spec> ...]`. Docs: "aliases: add, i, in, ins, inst, insta, instal, isnt, isnta, isntal, isntall" (identical in v11 and v12 docs).

- Bare `npm install` (no args, in a package dir): "Install the dependencies to the local node_modules folder ... By default, npm install will install all modules listed as dependencies in package.json." With `-g` it installs the current package globally. `--production` / `NODE_ENV=production` skips devDependencies.
- Save flags: `-P, --save-prod` (default), `-D, --save-dev`, `--save-peer`, `-O, --save-optional`, `--no-save`, `-E, --save-exact`, `-B, --save-bundle`. Global: `-g, --global`.
- `npm install <folder>` (e.g. `./sub-package`, `../../other-package --install-links`). Package-spec docs: "should always be prefixed with a / or ./ ... npm currently will parse a string with more than one / in it as a folder".
- `npm install <tarball file>` (`./package.tgz`); `npm install <tarball url>`: "the argument must start with "http://" or "https://"".
- `npm install [<@scope>/]<name>`, `@<tag>`, `@<version>`, `@<version range>` (e.g. `sax@latest`, `sax@0.1.1`, `sax@">=0.1.0 <0.2.0"`, `@myorg/privatepackage@"16 - 17"`). A scope without `@` is treated as a GitHub repo: "if you do not include the @-symbol on your scope name, npm will interpret this as a GitHub repository".
- Aliases: `npm install <alias>@npm:<name>` (e.g. `my-react@npm:react`, `jquery2@npm:jquery@2`, `semver@npm:@npmcli/semver-with-patch`). The real package is after `npm:`, and it may be scoped and versioned.
- Git: `<protocol>` is one of `git, git+ssh, git+http, git+https, git+file` (e.g. `git+ssh://git@github.com:npm/cli.git#v1.0.27`, `#semver:^5.0`, `git+https://isaacs@github.com/npm/cli.git`). Shorthands: `<githubname>/<githubrepo>[#<commit-ish>]`, `github:<user>/<repo>`, `gist:[<user>/]<id>`, `bitbucket:<user>/<repo>`, `gitlab:<user>/<repo>`. Also `https://github.com/npm/cli.git` and `git@github.com:npm/cli.git`.
- `file:` protocol: npm-install docs mention "file: protocol dependencies" (via `--install-links`). The package-spec page lists folders/tarballs as paths rather than `file:` specs. `file:` mainly appears in package.json; yarn documents `file:`/`link:` on the CLI.
- `npx`: `npx -- <pkg>[@<version>] [args...]`, `npx --package=<pkg>[@<version>] -- <cmd> [args...]`, `npx -c '<cmd> [args...]'`. `npm exec` has `alias: x`. In npx, `-p` is short for `--package` (in npm, `-p` means `--parseable`). Missing packages are installed into the npm cache after a prompt ("suppressed by providing either --yes or --no"; `-y`). Docs: "To prevent security and user-experience problems from mistyping package names, npx prompts before installing anything." `--package` may be repeated, and a `--package` placed after positional args is passed to the command.

### npm E404 output (observed)

Command (empty scratch dir, empty userconfig): `npm install --dry-run --no-audit --no-fund --userconfig <empty> --cache <scratch> --registry https://registry.npmjs.org/ slopguard-verify-nonexistent-zq9x` (npm 11.9.0)
- **exit code 1**, stdout empty, stderr:
```
npm error code E404
npm error 404 Not Found - GET https://registry.npmjs.org/slopguard-verify-nonexistent-zq9x - Not found
npm error 404
npm error 404  The requested resource 'slopguard-verify-nonexistent-zq9x@*' could not be found or you do not have permission to access it.
npm error 404
npm error 404 Note that you can also install from a
npm error 404 tarball, folder, http url, or git url.
npm error A complete log of this run can be found in: <path>
```
(An `npm notice` update banner was also printed and is omitted here.)
- **Wording changed in npm 11.5.0.** `error-message.js` at v10.9.2, v11.0.0, v11.2.0, v11.3.0 and v11.4.0 uses `'<pkgid>' is not in this registry.`. v11.5.0, v11.6.0, v11.21.3, v12.0.0 and `latest` (12.2.3) use `The requested resource '<pkgid>' could not be found or you do not have permission to access it.`. Older npm (<= 9) prefixed lines with `npm ERR!` instead of `npm error` (not re-verified here). Match on `code E404` and `404 Not Found - GET`, not on the detail sentence.
- `404 Not Found - GET <url> - Not found` is built by npm-registry-fetch `HttpErrorGeneral`: `${res.status} ${res.statusText} - ${METHOD} ${uri}${" - " + body.error}`, and `error-message.js` strips the leading `404 `. The trailing `- Not found` is the registry's `{"error":"Not found"}` body.
- Exit code: `getExitCodeFromError` returns `err.errno`/numeric `err.code` if present; HTTP errors have `code: 'E404'` (string), so `exitCode = ... || 1` gives **1**.
- If the name is also invalid, npm adds `404 This package name is not valid, because` plus numbered reasons.

## uv

- `uv add [OPTIONS] <PACKAGES|--requirements <REQUIREMENTS>>`. PACKAGES are "PEP 508 requirements (e.g., ruff==0.5.0)". Options include `-r/--requirements/--requirement`, `-c/--constraints`, `--dev`, `--optional <extra>`, `--group <group>`, `--editable`, `--raw/--raw-sources`, `--script <script>`, `--branch/--tag/--rev`, `--index <index>`, `--default-index`, `-i/--index-url` (deprecated), `--extra-index-url` (deprecated, "use --index instead"), `-f/--find-links`, `--exclude-newer`, `--frozen`, `--no-sync`, `-m/--marker`, `--extra`, `--package`, `--bounds`. Docs: "If any of the requested dependencies cannot be found, uv will exit with an error, unless the --frozen flag is provided, in which case uv will add the dependencies verbatim without checking that they exist".
- `uv pip install [OPTIONS] <PACKAGE|--requirements <REQUIREMENTS>|--editable <EDITABLE>|--group <GROUP>>`. Options include `-r`, `-c`, `--overrides`, `-b/--build-constraints`, `-e/--editable`, `--no-deps`, `-i/--index-url`, `--extra-index-url`, `--index`, `--default-index`, `-f/--find-links`, `--no-index`, `--index-strategy`, `--group`, `--extra`, `--all-extras`, `--exclude-newer`, `-t/--target`, `--prefix`, `--system`, `--user`, `--dry-run`, `--prerelease` (no `--pre`), `--only-binary`, `--no-binary`, `--torch-backend`.
- `uvx` is "a convenient alias for uv tool run, their behavior is identical" (`uv tool run [OPTIONS] [COMMAND]`).
- uv's "package not found" message and exit code: NOT verified (uv not installed; no doc wording found).

## Yarn

- Berry (`yarnpkg.com/cli/add`): `yarn add ...`; examples `yarn add lodash`, `lodash@1.2.3`, `lodash@https://github.com/lodash/lodash`, `lodash@github:lodash/lodash`, `lodash@lodash/lodash`, `lodash-es@lodash/lodash#es`, `local-package-name@file:../path/to/x.tgz`. Flags `-D,--dev`, `-P,--peer`, `-O,--optional`, `--prefer-dev`, `-E,--exact`, `-T,--tilde`.
- Classic: `yarn add <package...> [--dev/-D] [--peer/-P] [--optional/-O] [--exact/-E] [--tilde/-T] [--ignore-workspace-root-check/-W]`; `yarn add <alias-package>@npm:<package>`; `file:/path/to/folder`, `file:/path/to/tarball.tgz`, `link:/path`, `<git remote url>[#branch/commit/tag]`, remote tarball URLs.
- Bare `yarn` / `yarn install` installs from package.json (common knowledge; not re-read here).

## pnpm

- `pnpm add <pkg>`: `pnpm add sax`, `-D` (`--save-dev`, also `-d`), `-O` (`--save-optional`, also `-o`), `-E` (`--save-exact`, also `-e`), `-g`, `sax@next`, `sax@3.0.0`, `lodash@npm:awesome-lodash`, `babel-core@npm:@babel/core@8.0.6`, `jsr:@scope/pkg`, `npm:pkg@^1.0.0`, `workspace:pkg@*`.
- **Cross-ecosystem: current pnpm docs show `pnpm add pypi:httpx` ("Add a Python package"), `pnpm add crate:serde` (Cargo crate), and Package URLs `pnpm add pkg:npm/express@4.18.2`, `pkg:pypi/requests@2.31.0`, `pkg:cargo/serde@1.0.188`.** A pnpm shim must route `pypi:` / `pkg:pypi/` names to the PyPI checker. `pnpm add rust@1.95` / `node@22` / `yarn@4` are special runtime/toolchain specs.
- `pnpm install` has alias `i` and installs all dependencies for the project.

## Verdicts

| # | Claim | Verdict |
|---|---|---|
| I1 | pip `-r/--requirement`, `-c/--constraint`, `-e/--editable`, `--no-deps`, `-i/--index-url`, `--extra-index-url`, `-f/--find-links`, `--no-index` | VERIFIED (docs 26.3.1) |
| I2 | pip new name sources: `--requirements-from-script` (PEP 723), `--group`, `pylock.toml` via `-r` | VERIFIED (docs) |
| I3 | Extras `name[a,b]`, markers `; python_version < "3.7"`, direct URL `name @ url` (PEP 508 grammar) | VERIFIED |
| I4 | VCS `git+https://...#egg=name` supported, legacy/discouraged, prefer `name @ git+...` | VERIFIED |
| I5 | Local paths, wheels, archives and URLs as positional args | VERIFIED |
| I6 | Requirements file supports nested `-r`/`-c`, inline options, `\` continuations, `#` comments | VERIFIED |
| I7 | pip missing package prints `ERROR: Could not find a version that satisfies the requirement X (from versions: none)` then `ERROR: No matching distribution found for X`, exit code 1 | VERIFIED (observed pip 25.3 + pip main source) |
| I8 | pip wording may read "Could not find a final version ..." under only-final release control | VERIFIED (source) |
| I9 | npm aliases `add, i, in, ins, inst, insta, instal, isnt, isnta, isntal, isntall` | VERIFIED (v11 + v12 docs) |
| I10 | npm alias spec `alias@npm:real@ver`, scopes `@scope/name`, tarball URLs (`http(s)://`), git specs (`github:`, `gist:`, `bitbucket:`, `gitlab:`, `user/repo`, `git+https`, `git+ssh`, `git://`), folders, dist-tags | VERIFIED |
| I11 | `file:` specs on the npm CLI | UNVERIFIED for `npm install file:...` (docs only mention `file:` dependencies in package.json/`--install-links`; yarn documents `file:` explicitly) |
| I12 | Bare `npm install` reads package.json | VERIFIED |
| I13 | `-D/--save-dev`, `-O`, `-E`, `-P`, `--no-save`, `-g` flags | VERIFIED |
| I14 | `npx <pkg>` installs missing packages into the cache after a prompt (`--yes`/`--no`); `npm exec` alias `x`; npx `-p` = `--package` | VERIFIED |
| I15 | npm E404 output: `npm error code E404` / `npm error 404 Not Found - GET https://registry.npmjs.org/x - Not found`, exit code 1 | VERIFIED (observed npm 11.9.0 + source) |
| I16 | npm E404 detail sentence `'x@*' is not in this registry.` | UNVERIFIED for current npm: true only for npm < 11.5.0. From 11.5.0 the sentence is `The requested resource 'x@*' could not be found or you do not have permission to access it.` (observed) |
| I17 | npm < 10 prefix `npm ERR!` | UNVERIFIED (not re-checked) |
| I18 | uv `uv add` / `uv pip install` syntax and options as listed; `uvx` = `uv tool run` | VERIFIED (docs) |
| I19 | uv not-found error text / exit code | UNVERIFIED |
| I20 | yarn add (Berry + Classic) syntax, `@npm:` aliases, `file:`/`link:`, git specs, `-D/-P/-O/-E/-T` | VERIFIED (docs) |
| I21 | pnpm add / install syntax, `i` alias, `-D/-O/-E/-g`, `npm:`/`jsr:`/`workspace:` | VERIFIED (docs) |
| I22 | pnpm can add PyPI and Cargo packages (`pypi:`, `crate:`, `pkg:pypi/...` purls) | VERIFIED (docs; not run) |
| I23 | yarn / pnpm not-found error strings and exit codes | UNVERIFIED (not run; not researched) |
