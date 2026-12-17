"""npm 11.9.0 option tables: every config key nopt accepts, from npm's own definitions.

Fixtures under option-tables/: npm-11.9.0_config-definitions.json (types and shorthands, read
from @npmcli/config), each verb's ``--help`` and the bundled ``config.md``.

nopt reads options anywhere (before or after the verb), accepts every config key on every
command, single-dash long options (``-registry=URL``), values on flags (``--save=false``),
strung-together single-letter flags, and unambiguous prefixes of any config name. Prefixes are
refused here, even with ``--slopguard-allow-unknown``. Names that end in ``registry`` or
abbreviate ``registry``, ``userconfig`` or ``globalconfig`` are classified as package sources
even when unknown (``--@scope:registry``). npx stops reading options at the first positional
(bin/npx-cli.js); ``npm exec`` reads them anywhere unless ``--`` ends them.
"""

import re
from dataclasses import replace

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
RUNNER_SYNTAX = replace(SYNTAX, stop_at_positional=True)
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
    --no-_auth                     : flag
    --access                       : value
    --no-access                    : flag
    -a --all                       : flag
    --no-all                       : flag
    --allow-git                    : value
    --no-allow-git                 : flag
    --allow-same-version           : flag
    --no-allow-same-version        : flag
    --also                         : value
    --no-also                      : flag
    --audit                        : flag
    --no-audit                     : flag
    --audit-level                  : value
    --no-audit-level               : flag
    --auth-type                    : value
    --no-auth-type                 : flag
    --enjoy-by --before            : value
    --no-before                    : flag
    --bin-links                    : flag
    --no-bin-links                 : flag
    --browser                      : value
    --no-browser                   : flag
    --bypass-2fa                   : flag
    --no-bypass-2fa                : flag
    --ca                           : source
    --no-ca                        : source-flag
    --cache                        : value
    --no-cache                     : flag
    --cache-max                    : value
    --no-cache-max                 : flag
    --cache-min                    : value
    --no-cache-min                 : flag
    --cafile                       : source
    --no-cafile                    : source-flag
    -c --call                      : forbidden
    --no-call                      : flag
    --cert                         : source
    --no-cert                      : source-flag
    --cidr                         : value
    --no-cidr                      : flag
    --color                        : flag optional=always
    --no-color                     : flag
    --commit-hooks                 : flag
    --no-commit-hooks              : flag
    --cpu                          : value
    --no-cpu                       : flag
    --depth                        : value
    --no-depth                     : flag
    --desc --description           : flag
    --no-description               : flag
    --dev                          : flag
    --no-dev                       : flag
    --diff                         : value
    --no-diff                      : flag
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
    --no-expect-result-count       : flag
    --expect-results               : flag optional=null
    --no-expect-results            : flag
    --expires                      : value
    --no-expires                   : flag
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
    --no-https-proxy               : source-flag
    --if-present                   : flag
    --no-if-present                : flag
    --ignore-scripts               : flag
    --no-ignore-scripts            : flag
    --include                      : value
    --no-include                   : flag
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
    --no-install-strategy          : flag
    --json                         : flag
    --no-json                      : flag
    --key                          : source
    --no-key                       : source-flag
    --legacy-bundling              : flag
    --no-legacy-bundling           : flag
    --legacy-peer-deps             : flag
    --no-legacy-peer-deps          : flag
    --libc                         : value
    --no-libc                      : flag
    --link                         : flag
    --no-link                      : flag
    --local-address                : value
    --no-local-address             : flag
    -L --location                  : target global
    --no-location                  : flag
    --lockfile-version             : value
    --no-lockfile-version          : flag
    --loglevel                     : value
    --no-loglevel                  : flag
    --logs-dir                     : value
    --no-logs-dir                  : flag
    --logs-max                     : value
    --no-logs-max                  : flag
    -l --long                      : flag
    --no-long                      : flag
    --maxsockets                   : value
    --no-maxsockets                : flag
    -m --message                   : value nodash
    --no-message                   : flag
    --name                         : value
    --no-name                      : flag
    --node-gyp                     : value
    --no-node-gyp                  : flag
    --node-options                 : forbidden  # NODE_OPTIONS: --require any code
    --no-node-options              : flag
    --noproxy                      : source
    --no-noproxy                   : source-flag
    --offline                      : flag
    --no-offline                   : flag
    --omit                         : value
    --no-omit                      : flag
    --omit-lockfile-registry-resolved : flag
    --no-omit-lockfile-registry-resolved : flag
    --only                         : value
    --no-only                      : flag
    --optional                     : flag optional=null
    --no-optional                  : flag
    --orgs                         : value
    --no-orgs                      : flag
    --orgs-permission              : value
    --no-orgs-permission           : flag
    --os                           : value
    --no-os                        : flag
    --otp                          : value
    --no-otp                       : flag
    --pack-destination             : target
    --no-pack-destination          : flag
    --package                      : value package
    --no-package                   : flag
    --package-lock                 : flag resolution
    --no-package-lock              : flag resolution
    --package-lock-only            : flag
    --no-package-lock-only         : flag
    --packages                     : value
    --no-packages                  : flag
    --packages-all                 : flag
    --no-packages-all              : flag
    --packages-and-scopes-permission : value
    --no-packages-and-scopes-permission : flag
    --porcelain --parseable        : flag
    --no-parseable                 : flag
    --password                     : value
    --no-password                  : flag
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
    --no-production                : flag
    --progress                     : flag
    --no-progress                  : flag
    --provenance                   : flag
    --no-provenance                : flag
    --provenance-file              : value
    --no-provenance-file           : flag
    --proxy                        : source
    --no-proxy                     : source-flag
    --readonly --read-only         : flag
    --no-read-only                 : flag
    --rebuild-bundle               : flag
    --no-rebuild-bundle            : flag
    --reg --registry               : source
    --no-registry                  : source-flag
    --replace-registry-host        : source
    --no-replace-registry-host     : source-flag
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
    --no-sbom-format               : flag
    --sbom-type                    : value
    --no-sbom-type                 : flag
    --scope                        : source
    --no-scope                     : source-flag
    --scopes                       : value
    --no-scopes                    : flag
    --script-shell                 : value
    --no-script-shell              : flag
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
    --tag                          : value nodash
    --no-tag                       : flag
    --tag-version-prefix           : value nodash
    --no-tag-version-prefix        : flag
    --timing                       : flag
    --no-timing                    : flag
    --token-description            : value
    --no-token-description         : flag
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
    --no-which                     : flag
    -w --workspace                 : target workspace
    --no-workspace                 : flag
    --ws --workspaces              : target-flag workspace
    --no-workspaces                : flag
    --workspaces-update            : flag
    --no-workspaces-update         : flag
    -y --yes                       : flag optional=null
    --no-yes                       : flag
    --dd --ddd --local --no --quiet --silent --verbose -d -n -q -s : flag
    """
)
# ``-p`` and ``--shell`` mean something else to bin/npx-cli.js than to npm itself.
_NPM_ONLY = specs(
    """
    -p                        : flag      # --parseable
    --shell                   : value nodash
    --no-shell                : flag
    """
)
_NPX_ONLY = specs(
    """
    -p                        : value package  # --package
    --shell                   : value     # --script-shell
    --no-shell                : flag
    --no-install              : flag      # --yes=false
    """
)


def _table(verb: str, extra: tuple[OptionSpec, ...], syntax: Syntax = SYNTAX) -> OptionTable:
    return OptionTable("npm", verb, merge(CONFIG, extra), syntax, PATTERNS)


NPM_INSTALL = _table("install", _NPM_ONLY)
NPM_CI = _table("ci", _NPM_ONLY)
NPM_EXEC = _table("exec", _NPM_ONLY)
NPX = _table("npx", _NPX_ONLY, RUNNER_SYNTAX)
NPM_ANY = _table("", _NPM_ONLY)  # options before the verb
