"""npm 11.9.0 option tables: every config key nopt accepts, from npm's own definitions.

Fixtures under option-tables/: npm-11.9.0_config-definitions.json (types and shorthands, read
from @npmcli/config), each verb's ``--help`` and the bundled ``config.md``.

nopt reads options anywhere (before or after the verb), accepts every config key on every
command, single-dash long options (``-registry=URL``), values on flags (``--save=false``),
strung-together single-letter flags, and unambiguous prefixes of any config name. Prefixes are
refused here, even with ``--slopguard-allow-unknown``. Names that end in ``registry`` or
abbreviate ``registry``, ``userconfig`` or ``globalconfig`` are classified as package sources
even when unknown (``--@scope:registry``). ``npm exec`` reads options anywhere unless ``--``
ends them. npx (bin/npx-cli.js) first rewrites its arguments and puts ``--`` before what it
takes for the package, then runs ``npm exec``: the ``NPX_*`` data below is what that pre-scan
needs (adapters/commands/npx.py).

A flag takes a following word as its value the way nopt's Boolean branch does
(nopt-lib.js:338-405): ``true``/``false``, the literal words and ``null`` of its type list,
a number when the list has ``Number``, any word not starting ``-x`` when it has ``String``.
``--no-<key>`` always takes that branch with the key's own type list (``--no-color always``,
``--no-browser word``). A ``String`` option leaves a following ``-x``/``--x`` alone
(``nodash``, nopt-lib.js:408-415).
"""

import re
from collections.abc import Mapping

from slopguard.adapters.commands.options import (
    Abbreviation,
    OptionKind,
    OptionSpec,
    OptionTable,
    Syntax,
    merge,
    specs,
)

SYNTAX = Syntax(
    abbreviation=Abbreviation.REFUSED,
    short_attached_value=False,
    single_dash_long=True,
    flag_values=True,
)
_SOURCE = OptionSpec(("<pattern>",), OptionKind.SOURCE, takes_value=True)
PATTERNS = (
    (
        re.compile(
            r"registry$|^reg(?:i(?:s(?:t(?:r(?:y)?)?)?)?)?$"
            r"|^userc(?:o(?:n(?:f(?:i(?:g)?)?)?)?)?$|^globalc(?:o(?:n(?:f(?:i(?:g)?)?)?)?)?$",
            re.IGNORECASE,
        ),
        _SOURCE,
    ),
)

# Every config key of npm 11.9.0 with its shorthands (npm-11.9.0_config-definitions.json):
# nopt accepts each of them, and ``--no-<key>``, on every command (OT28, OT31). Values follow
# the nopt type; classes follow option-tables.md, with ADR 0008's two departures: ``--cache``
# only takes a value (slopguard checks names against the registry, so a pre-seeded cache does
# not hide one), and the options naming a local executable (``--git``, ``--script-shell``,
# ``--node-gyp``, ...) only take a value: they cannot add a package slopguard has not seen.
# ``--call`` and ``--node-options`` are forbidden: each runs code that can install anything.
CONFIG = specs(
    """
    --_auth                        : value
    --no-_auth                     : flag optional=null +string
    --access                       : value
    --no-access                    : flag optional=null,public,restricted
    -a --all                       : flag
    --no-all                       : flag
    --allow-git                    : value
    --no-allow-git                 : flag optional=all,none,root
    --allow-same-version           : flag
    --no-allow-same-version        : flag
    --also                         : value
    --no-also                      : flag optional=dev,development,null
    --audit                        : flag
    --no-audit                     : flag
    --audit-level                  : value
    --no-audit-level               : flag optional=critical,high,info,low,moderate,none,null
    --auth-type                    : value
    --no-auth-type                 : flag optional=legacy,web
    --enjoy-by --before            : value resolution
    --no-before                    : flag optional=null
    --bin-links                    : flag
    --no-bin-links                 : flag
    --browser                      : flag optional=null +string
    --no-browser                   : flag optional=null +string
    --bypass-2fa                   : flag
    --no-bypass-2fa                : flag
    --ca                           : source
    --no-ca                        : source-flag optional=null +string
    --cache                        : value
    --no-cache                     : flag
    --cache-max                    : value
    --no-cache-max                 : flag
    --cache-min                    : value
    --no-cache-min                 : flag
    --cafile                       : source
    --no-cafile                    : source-flag
    -c --call                      : forbidden nodash
    --no-call                      : flag
    --cert                         : source
    --no-cert                      : source-flag optional=null +string
    --cidr                         : value
    --no-cidr                      : flag optional=null +string
    --color                        : flag optional=always
    --no-color                     : flag optional=always
    --commit-hooks                 : flag
    --no-commit-hooks              : flag
    --cpu                          : value
    --no-cpu                       : flag optional=null +string
    --depth                        : value
    --no-depth                     : flag optional=null +number
    --desc --description           : flag
    --no-description               : flag
    --dev                          : flag
    --no-dev                       : flag
    --diff                         : value
    --no-diff                      : flag +string
    --diff-dst-prefix              : value nodash
    --no-diff-dst-prefix           : flag
    --diff-ignore-all-space        : flag
    --no-diff-ignore-all-space     : flag
    --diff-name-only               : flag
    --no-diff-name-only            : flag
    --diff-no-prefix               : flag
    --no-diff-no-prefix            : flag
    --diff-src-prefix              : value nodash
    --no-diff-src-prefix           : flag
    --diff-text                    : flag
    --no-diff-text                 : flag
    --diff-unified                 : value
    --no-diff-unified              : flag
    --dry-run                      : flag
    --no-dry-run                   : flag
    --editor                       : value nodash
    --no-editor                    : flag
    --engine-strict                : flag
    --no-engine-strict             : flag
    --expect-result-count          : value
    --no-expect-result-count       : flag optional=null +number
    --expect-results               : flag optional=null
    --no-expect-results            : flag optional=null
    --expires                      : value
    --no-expires                   : flag optional=null +number
    --fetch-retries                : value
    --no-fetch-retries             : flag
    --fetch-retry-factor           : value
    --no-fetch-retry-factor        : flag
    --fetch-retry-maxtimeout       : value
    --no-fetch-retry-maxtimeout    : flag
    --fetch-retry-mintimeout       : value
    --no-fetch-retry-mintimeout    : flag
    --fetch-timeout                : value
    --no-fetch-timeout             : flag
    -f --force                     : flag
    --no-force                     : flag
    --foreground-scripts           : flag
    --no-foreground-scripts        : flag
    --format-package-lock          : flag
    --no-format-package-lock       : flag
    --fund                         : flag
    --no-fund                      : flag
    --git                          : value nodash
    --no-git                       : flag
    --git-tag-version              : flag
    --no-git-tag-version           : flag
    -g --global                    : target-flag global
    --no-global                    : flag
    --global-style                 : flag
    --no-global-style              : flag
    --globalconfig                 : source
    --no-globalconfig              : source-flag
    --heading                      : value nodash
    --no-heading                   : flag
    --https-proxy                  : source
    --no-https-proxy               : source-flag optional=null
    --if-present                   : flag
    --no-if-present                : flag
    --ignore-scripts               : flag
    --no-ignore-scripts            : flag
    --include                      : value
    --no-include                   : flag optional=dev,optional,peer,prod
    --include-staged               : flag
    --no-include-staged            : flag
    --iwr --include-workspace-root : target-flag
    --no-include-workspace-root    : flag
    --init-author-email            : value nodash
    --no-init-author-email         : flag
    --init-author-name             : value nodash
    --no-init-author-name          : flag
    --init-author-url              : value
    --no-init-author-url           : flag
    --init-license                 : value nodash
    --no-init-license              : flag
    --init-module                  : value
    --no-init-module               : flag
    --init-private                 : flag
    --no-init-private              : flag
    --init-type                    : value nodash
    --no-init-type                 : flag
    --init-version                 : value
    --no-init-version              : flag
    --init.author.email            : value nodash
    --no-init.author.email         : flag
    --init.author.name             : value nodash
    --no-init.author.name          : flag
    --init.author.url              : value
    --no-init.author.url           : flag
    --init.license                 : value nodash
    --no-init.license              : flag
    --init.module                  : value
    --no-init.module               : flag
    --init.version                 : value
    --no-init.version              : flag
    --install-links                : flag
    --no-install-links             : flag
    --install-strategy             : value
    --no-install-strategy          : flag optional=hoisted,linked,nested,shallow
    --json                         : flag
    --no-json                      : flag
    --key                          : source
    --no-key                       : source-flag optional=null +string
    --legacy-bundling              : flag
    --no-legacy-bundling           : flag
    --legacy-peer-deps             : flag
    --no-legacy-peer-deps          : flag
    --libc                         : value
    --no-libc                      : flag optional=null +string
    --link                         : flag
    --no-link                      : flag
    --local-address                : value
    --no-local-address             : forbidden-flag  # takes this host's IP addresses
    -L --location                  : target global
    --no-location                  : flag optional=global,project,user
    --lockfile-version             : value
    --no-lockfile-version          : flag optional=1,2,3,null
    --loglevel                     : value
    --no-loglevel                  : flag optional=error,http,info,notice,silent,silly,verbose,warn
    --logs-dir                     : value
    --no-logs-dir                  : flag optional=null
    --logs-max                     : value
    --no-logs-max                  : flag
    -l --long                      : flag
    --no-long                      : flag
    --maxsockets                   : value
    --no-maxsockets                : flag
    -m --message                   : value nodash
    --no-message                   : flag
    --name                         : value
    --no-name                      : flag optional=null +string
    --node-gyp                     : value
    --no-node-gyp                  : flag
    --node-options                 : forbidden  # NODE_OPTIONS: --require any code
    --no-node-options              : forbidden-flag optional=null +string  # sets node-options
    --noproxy                      : source
    --no-noproxy                   : source-flag +string
    --offline                      : flag
    --no-offline                   : flag
    --omit                         : value
    --no-omit                      : flag optional=dev,optional,peer
    --omit-lockfile-registry-resolved : flag
    --no-omit-lockfile-registry-resolved : flag
    --only                         : value
    --no-only                      : flag optional=null,prod,production
    --optional                     : flag optional=null
    --no-optional                  : flag optional=null
    --orgs                         : value
    --no-orgs                      : flag optional=null +string
    --orgs-permission              : value
    --no-orgs-permission           : flag optional=no-access,null,read-only,read-write
    --os                           : value
    --no-os                        : flag optional=null +string
    --otp                          : value
    --no-otp                       : flag optional=null +string
    --pack-destination             : target nodash
    --no-pack-destination          : flag
    --package                      : value package
    --no-package                   : forbidden-flag +string  # sets package
    --package-lock                 : flag resolution
    --no-package-lock              : flag resolution
    --package-lock-only            : flag
    --no-package-lock-only         : flag
    --packages                     : value
    --no-packages                  : flag optional=null +string
    --packages-all                 : flag
    --no-packages-all              : flag
    --packages-and-scopes-permission : value
    --no-packages-and-scopes-permission : flag optional=no-access,null,read-only,read-write
    --porcelain --parseable        : flag
    --no-parseable                 : flag
    --password                     : value
    --no-password                  : flag optional=null +string
    --prefer-dedupe                : flag
    --no-prefer-dedupe             : flag
    --prefer-offline               : flag
    --no-prefer-offline            : flag
    --prefer-online                : flag
    --no-prefer-online             : flag
    -C --prefix                    : target project
    --no-prefix                    : flag
    --preid                        : value nodash
    --no-preid                     : flag
    --production                   : flag optional=null
    --no-production                : flag optional=null
    --progress                     : flag
    --no-progress                  : flag
    --provenance                   : flag
    --no-provenance                : flag
    --provenance-file              : value
    --no-provenance-file           : flag
    --proxy                        : source
    --no-proxy                     : source-flag optional=null
    --readonly --read-only         : flag
    --no-read-only                 : flag
    --rebuild-bundle               : flag
    --no-rebuild-bundle            : flag
    --reg --registry               : source
    --no-registry                  : source-flag
    --replace-registry-host        : source
    --no-replace-registry-host     : source-flag optional=always,never,npmjs +string
    -S --save                      : flag
    --no-save                      : flag
    -B --save-bundle               : flag
    --no-save-bundle               : flag
    -D --save-dev                  : flag
    --no-save-dev                  : flag
    -E --save-exact                : flag
    --no-save-exact                : flag
    -O --save-optional             : flag
    --no-save-optional             : flag
    --save-peer                    : flag
    --no-save-peer                 : flag
    --save-prefix                  : value nodash
    --no-save-prefix               : flag
    -P --save-prod                 : flag
    --no-save-prod                 : flag
    --sbom-format                  : value
    --no-sbom-format               : flag optional=cyclonedx,spdx
    --sbom-type                    : value
    --no-sbom-type                 : flag optional=application,framework,library
    --scope                        : source nodash
    --no-scope                     : source-flag
    --scopes                       : value
    --no-scopes                    : flag optional=null +string
    --script-shell                 : value
    --no-script-shell              : flag optional=null +string
    --searchexclude                : value nodash
    --no-searchexclude             : flag
    --searchlimit                  : value
    --no-searchlimit               : flag
    --searchopts                   : value nodash
    --no-searchopts                : flag
    --searchstaleness              : value
    --no-searchstaleness           : flag
    --shrinkwrap                   : flag resolution
    --no-shrinkwrap                : flag resolution
    --sign-git-commit              : flag
    --no-sign-git-commit           : flag
    --sign-git-tag                 : flag
    --no-sign-git-tag              : flag
    --strict-peer-deps             : flag
    --no-strict-peer-deps          : flag
    --strict-ssl                   : source-flag
    --no-strict-ssl                : source-flag
    --tag                          : value nodash resolution
    --no-tag                       : flag
    --tag-version-prefix           : value nodash
    --no-tag-version-prefix        : flag
    --timing                       : flag
    --no-timing                    : flag
    --token-description            : value
    --no-token-description         : flag optional=null +string
    --umask                        : value
    --no-umask                     : flag
    --unicode                      : flag
    --no-unicode                   : flag
    --update-notifier              : flag
    --no-update-notifier           : flag
    -? -H -h --help --usage        : flag
    --no-usage                     : flag
    --user-agent                   : value nodash
    --no-user-agent                : flag
    --userconfig                   : source
    --no-userconfig                : source-flag
    -v --version                   : flag
    --no-version                   : flag
    --versions                     : flag
    --no-versions                  : flag
    --viewer                       : value nodash
    --no-viewer                    : flag
    --which                        : value
    --no-which                     : flag optional=null +number
    -w --workspace                 : target workspace
    --no-workspace                 : target-flag workspace +string  # sets workspace
    --ws --workspaces              : target-flag workspace optional=null
    --no-workspaces                : flag optional=null
    --workspaces-update            : flag
    --no-workspaces-update         : flag
    -y --yes                       : flag optional=null
    -n --no --no-yes               : flag optional=null
    --dd --ddd --local --quiet --silent --verbose -d -q -s : flag
    """
)
# npm's own meaning; npx rewrites ``-p`` and ``--shell`` before npm reads them (NPX_REWRITES).
_NPM_ONLY = specs(
    """
    -p                        : flag      # --parseable
    --shell                   : value nodash
    --no-shell                : flag
    """
)


def _shorthands(text: str) -> Mapping[str, tuple[str, ...]]:
    rows = (line.split() for line in text.splitlines() if line.strip())
    return {row[0]: tuple(row[1:]) for row in rows}


# @npmcli/config shorthands (npm-11.9.0_config-definitions.json): npx expands them itself.
SHORTHANDS = _shorthands(
    """
    enjoy-by --before
    d --loglevel info
    dd --loglevel verbose
    ddd --loglevel silly
    quiet --loglevel warn
    q --loglevel warn
    s --loglevel silent
    silent --loglevel silent
    verbose --loglevel verbose
    desc --description
    help --usage
    local --no-global
    n --no-yes
    no --no-yes
    porcelain --parseable
    readonly --read-only
    reg --registry
    iwr --include-workspace-root
    ws --workspaces
    a --all
    c --call
    f --force
    g --global
    L --location
    l --long
    m --message
    p --parseable
    C --prefix
    S --save
    B --save-bundle
    D --save-dev
    E --save-exact
    O --save-optional
    P --save-prod
    ? --usage
    H --usage
    h --usage
    v --version
    w --workspace
    y --yes
    """
)
# bin/npx-cli.js:10-59. npx drops a removed option, and the word after one that took a value.
NPX_REMOVED = frozenset(
    {"always-spawn", "ignore-existing", "shell-auto-fallback", "npm", "node-arg", "n"}
)
# Keys npx always gives the next argument to, even one starting with "-".
NPX_VALUE_KEYS = frozenset(
    {"npm", "node-arg", "n", "package", "p", "cache", "userconfig", "call", "c", "shell"}
)
# Keys that never take a separate word: every config key whose type has Boolean (in the table
# exactly the ``--key`` flags), plus the ones npx lists itself.
NPX_SWITCHES = frozenset(
    {
        name.removeprefix("--")
        for spec in CONFIG
        if not spec.takes_value
        for name in spec.names
        if name.startswith("--") and not name.startswith("--no-")
    }
    | {"always-spawn", "ignore-existing", "shell-auto-fallback", "no-install", "quiet", "q"}
    | {"version", "v", "help", "h"}
)
# npx-cli.js:74-84: rewritten in place (``-p=x`` becomes ``--package=x``).
NPX_REWRITES = {"p": "--package", "shell": "--script-shell", "no-install": "--yes=false"}


def _table(verb: str, extra: tuple[OptionSpec, ...], syntax: Syntax = SYNTAX) -> OptionTable:
    return OptionTable("npm", verb, merge(CONFIG, extra), syntax, PATTERNS)


NPM_INSTALL = _table("install", _NPM_ONLY)
NPM_CI = _table("ci", _NPM_ONLY)
NPM_EXEC = _table("exec", _NPM_ONLY)
NPM_ANY = _table("", _NPM_ONLY)  # options before the verb
