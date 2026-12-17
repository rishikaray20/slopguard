"""pip option tables: pip 25.3 and 26.3.1 ``--help`` plus the parser's hidden names.

The hidden options and aliases come from each version's own parser
(pip-25.3_install_parser_options.json, pip-26.3.1_install_parser_options.json): ``--help``
prints only the first short and first long name of each option.

Fixtures: pip-25.3_pip-install--help.txt and pip-26.3.1_pip-install--help.txt. pip uses
optparse: a unique prefix of a long option is accepted as that option, an ambiguous or
unknown one is an error (docs/verification/option-tables.md). Expanding prefixes against the
union is safe for every listed version: a prefix unique in the union names the same option in
that version or none at all (pip then errors), and a prefix ambiguous in the union is refused.
The general options are accepted before and after the verb.

Role ``resolution`` marks options that change which versions pip picks: resolver mode passes
them on to its own dry run. ``source-build`` marks ``--no-binary``, which makes pip build
sdists (and fetch their build backends) where resolver mode only resolves wheels.
"""

from slopguard.adapters.commands.options import (
    Abbreviation,
    OptionTable,
    Syntax,
    merge,
    specs,
)

SYNTAX = Syntax(abbreviation=Abbreviation.UNIQUE_PREFIX)

GENERAL = specs(
    """
    -h --help                 : flag
    --debug                   : flag
    --isolated                : flag      # ignores env and config: only narrows sources
    --require-virtualenv --require-venv : flag
    --python                  : forbidden # re-runs pip under that interpreter, which reads its
                                          # own <prefix>/pip.ini (bypass review R1-r1-3)
    -v --verbose              : flag
    -V --version              : flag      # listed by 25.3 only
    -q --quiet                : flag
    --log --log-file --local-log : value
    --no-input                : flag
    --keyring-provider        : value
    --proxy                   : source    # a proxy can serve any package (R1-r1-5)
    --retries                 : value
    --timeout --default-timeout : value
    --exists-action           : value
    --trusted-host            : source    # trusts a (custom) host over plain http
    --cert                    : source    # replaces the trusted CA bundle (R1-r1-5)
    --client-cert             : source    # only a private index asks for one
    --cache-dir               : value
    --no-cache-dir            : flag
    --disable-pip-version-check : flag
    --no-color                : flag
    --use-feature             : value
    --use-deprecated          : value resolution  # legacy-resolver picks other versions
    --resume-retries          : value
    --no-proxy-env            : flag      # 26.3.1
    """
)

INSTALL_ONLY = specs(
    """
    -r --requirement          : value requirements
    -c --constraint           : value constraints
    --build-constraint        : value build-constraints  # read like -c (R1-r1-6)
    --no-deps --no-dependencies : flag
    --pre                     : flag resolution
    -e --editable             : value editable
    --dry-run                 : flag
    -t --target               : target
    --platform                : value resolution
    --python-version          : value resolution
    --implementation          : value resolution
    --abi                     : value resolution
    --user                    : target-flag
    --root                    : target
    --prefix                  : target
    --src --source --source-dir --source-directory : target
    -U --upgrade              : flag
    --upgrade-strategy        : value
    --force-reinstall         : flag
    -I --ignore-installed     : flag
    --ignore-requires-python  : flag resolution
    --no-build-isolation      : flag
    --check-build-dependencies : flag
    --break-system-packages   : flag
    -C --config-settings      : value
    --compile                 : flag
    --no-compile              : flag
    --no-warn-script-location : flag
    --no-warn-conflicts       : flag
    --no-binary               : value source-build  # builds sdists (R2-r1-6)
    --only-binary             : value
    --prefer-binary           : flag
    --require-hashes          : flag
    --progress-bar            : value
    --root-user-action        : value
    --report                  : value
    --group                   : value group
    --no-clean                : flag
    -i --index-url --pypi-url : source
    --extra-index-url         : source
    --no-index                : flag      # only narrows sources to --find-links
    -f --find-links           : source
    # 26.3.1 additions
    --requirements-from-script : value input  # PEP 723 inline metadata, not read here
    --only-deps --only-dependencies : flag  # the second name is hidden in --help
    --no-require-hashes       : flag
    --all-releases            : value resolution
    --only-final              : value resolution
    --refresh-package         : value
    --uploaded-prior-to       : value resolution
    """
)

# Registered by pip 25.3 but hidden from ``--help`` (optparse SUPPRESS_HELP).
HIDDEN = specs(
    """
    --no-python-version-warning : flag
    """
)
HIDDEN_INSTALL = specs(
    """
    --no-user --use-pep517    : flag
    """
)

PIP_GENERAL = OptionTable("pip", "", merge(GENERAL, HIDDEN), SYNTAX)
PIP_INSTALL = OptionTable(
    "pip", "install", merge(INSTALL_ONLY, HIDDEN_INSTALL, GENERAL, HIDDEN), SYNTAX
)
