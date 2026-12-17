"""yarn option tables from the official docs (UNVERIFIED: no yarn binary on the build host).

Fixtures: yarn-classic-docs_cli-{add,install}.txt and yarn-berry-docs_cli-{add,install,dlx}.txt.
The tables are the union of yarn 1 (classic) and yarn 2+ (berry); the two do not disagree on
any short letter. Syntax is read conservatively until a binary can be probed: no
abbreviations, no strung-together short flags, no attached short values.
"""

from dataclasses import replace

from slopguard.adapters.commands.options import Abbreviation, OptionTable, Syntax, merge, specs
from slopguard.adapters.commands.tables.npm import PATTERNS

SYNTAX = Syntax(abbreviation=Abbreviation.REFUSED, combined_short=False, short_attached_value=False)
RUNNER_SYNTAX = replace(SYNTAX, stop_at_positional=True)

_BOTH = specs(
    """
    --json                    : flag
    --mode                    : value
    --silent --verbose        : flag
    """
)
_ADD = specs(
    """
    -D --dev                  : flag
    -P --peer                 : flag
    -O --optional             : flag
    -E --exact                : flag
    -T --tilde                : flag
    -C --caret                : flag      # berry; not --cwd
    -F --fixed                : flag
    -W --ignore-workspace-root-check : flag
    --prefer-dev              : flag
    -i --interactive          : flag
    --cached                  : flag
    --no-time-gate            : flag
    --audit                   : flag
    """
)
_INSTALL = specs(
    """
    --check-files --flat --force --har --ignore-scripts --no-lockfile : flag
    --modules-folder          : target
    --production --prod       : flag
    --pure-lockfile --focus --frozen-lockfile --ignore-engines : flag
    --ignore-optional --offline --non-interactive --update-checksums : flag
    --audit --no-bin-links --link-duplicates : flag
    --immutable --immutable-cache --refresh-lockfile : flag
    --check-cache --check-resolutions --inline-builds : flag
    """
)
_DLX = specs(
    """
    -p --package              : value package
    -q --quiet                : flag
    """
)

YARN_ADD = OptionTable("yarn", "add", merge(_ADD, _BOTH), SYNTAX, PATTERNS)
YARN_INSTALL = OptionTable("yarn", "install", merge(_INSTALL, _BOTH), SYNTAX, PATTERNS)
YARN_DLX = OptionTable("yarn", "dlx", _DLX, RUNNER_SYNTAX, PATTERNS)
# Before the verb: nothing documented on these pages, so any option there is unknown.
YARN_ANY = OptionTable("yarn", "", (), SYNTAX, PATTERNS)
