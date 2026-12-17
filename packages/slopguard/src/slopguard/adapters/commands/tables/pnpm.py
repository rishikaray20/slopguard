"""pnpm option tables from the official docs (UNVERIFIED: no pnpm binary on the build host).

Fixtures: pnpm-docs_cli-{add,install,dlx-pnx}.txt (pnpm.io/cli/dlx now redirects to /cli/pnx).
``-P`` means ``--save-prod`` for ``add`` but ``--prod`` for ``install``, so each verb has its
own table. ``dlx --shell-mode`` (``-c``) runs a shell command and is forbidden. Syntax is read
conservatively until a binary can be probed.
"""

from dataclasses import replace

from slopguard.adapters.commands.options import Abbreviation, OptionTable, Syntax, merge, specs
from slopguard.adapters.commands.tables.npm import PATTERNS

SYNTAX = Syntax(
    abbreviation=Abbreviation.REFUSED,
    combined_short=False,
    short_attached_value=False,
    single_dash_long=True,
)
RUNNER_SYNTAX = replace(SYNTAX, stop_at_positional=True)

_SHARED = specs(
    """
    --minimum-release-age     : value
    --minimum-release-age-exclude : value
    --allow-build             : value
    --cpu                     : value
    --os                      : value
    --libc                    : value
    """
)
_ADD_AND_INSTALL = specs(
    """
    --force --lockfile-only --ignore-scripts --ignore-pnpmfile : flag
    --lockfile-dir            : target project
    --filter                  : target workspace
    --auto-dedupe             : flag
    """
)
_ADD = specs(
    """
    -P -p --save-prod         : flag
    -D -d --save-dev          : flag
    -O -o --save-optional     : flag
    -E -e --save-exact        : flag
    --save-build --save-tool --save-peer --save-types : flag
    --save-prefix             : value
    --tilde --save-catalog    : flag
    --save-catalog-name       : value
    --config                  : flag
    --ignore-workspace-root-check : flag
    -g --global               : target-flag global
    --workspace               : flag
    --prod --production --dev : flag
    --optional --no-optional --no-auto-dedupe : flag
    --registry                : source
    """
)
_INSTALL = specs(
    """
    -P --prod                 : flag
    -D --dev                  : flag
    --no-optional --optional --no-runtime : flag
    --ignore-workspace --offline --no-offline --prefer-offline --no-prefer-offline : flag
    --no-lockfile --dry-run --fix-lockfile --update-checksums : flag
    --frozen-lockfile --no-frozen-lockfile --prefer-frozen-lockfile : flag
    --ignore-manifest-check --trust-lockfile --merge-git-branch-lockfiles : flag
    --merge-git-branch-lockfiles-branch-pattern : value
    --reporter                : value
    --shamefully-hoist --no-ignore-scripts --frozen-store : flag
    --node-linker             : value
    --network-concurrency --fetch-timeout --fetch-warn-timeout-ms : value
    --fetch-min-speed-ki-bps --user-agent : value
    --pnpr-server             : source    # a resolution server other than the registry
    """
)
_DLX = specs(
    """
    --package                 : value package
    -c --shell-mode           : forbidden-flag   # runs a shell command
    -s --silent               : flag
    """
)

PNPM_ADD = OptionTable("pnpm", "add", merge(_ADD, _ADD_AND_INSTALL, _SHARED), SYNTAX, PATTERNS)
PNPM_INSTALL = OptionTable(
    "pnpm", "install", merge(_INSTALL, _ADD_AND_INSTALL, _SHARED), SYNTAX, PATTERNS
)
PNPM_DLX = OptionTable("pnpm", "dlx", merge(_DLX, _SHARED), RUNNER_SYNTAX, PATTERNS)
PNPM_ANY = OptionTable("pnpm", "", (), SYNTAX, PATTERNS)
