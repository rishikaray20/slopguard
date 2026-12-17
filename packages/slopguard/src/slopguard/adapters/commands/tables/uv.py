"""uv 0.13.16 option tables, from ``uv --help``, ``uv pip install --help`` and ``uv add --help``.

uv uses clap: no abbreviations, ``--opt=value``, ``-rfile`` and combined short flags. Global
options are accepted before the subcommand, between ``pip`` and ``install``, and after it.
Hidden options and aliases (not in ``--help``) come from a scan of uv-cli's source at the same
tag (uv-0.13.16_cli-source-options.json); uv has no abbreviations, so listing a name uv lacks
changes nothing.
"""

from slopguard.adapters.commands.options import OptionTable, Syntax, merge, specs

SYNTAX = Syntax(short_equals_strip=True)

GLOBAL = specs(
    """
    -n --no-cache             : flag
    --cache-dir               : value
    --managed-python          : flag environment
    --no-managed-python       : flag environment
    --no-python-downloads     : flag environment
    -q --quiet                : flag
    -v --verbose              : flag
    --color                   : value
    --system-certs            : flag
    --offline                 : flag
    --allow-insecure-host --trusted-host : source    # trusts a host over plain http
    --no-progress             : flag
    --directory               : target project
    --project                 : target project
    --config-file             : value input  # a uv.toml (dependencies, builds), not read here
    --no-config               : flag
    -h --help                 : flag
    """
)
VERSION = specs("-V --version : flag")

# Index, resolver, build, cache and Python options shared by ``uv pip install`` and ``uv add``.
SHARED = specs(
    """
    --index                   : source
    --default-index           : source
    -i --index-url            : source
    --extra-index-url         : source
    -f --find-links           : source
    --no-index                : flag
    --index-strategy          : value
    --keyring-provider        : value
    -U --upgrade              : flag
    -P --upgrade-package      : value
    --upgrade-group           : value
    --resolution              : value resolution
    --prerelease              : value resolution
    --prerelease-package      : value resolution
    --fork-strategy           : value
    --exclude-newer           : value resolution
    --exclude-newer-package   : value resolution
    --no-sources              : flag
    --no-sources-package      : value
    --reinstall --force-reinstall : flag
    --reinstall-package       : value
    --link-mode               : value
    --compile-bytecode --compile : flag
    -C --config-setting --config-settings : value
    --config-settings-package : value
    --no-build-isolation      : flag
    --no-build-isolation-package : value
    --no-build                : flag
    --require-build-hashes    : flag
    --refresh                 : flag
    --refresh-package         : value
    """
)

PIP_INSTALL_ONLY = specs(
    """
    -r --requirements --requirement : value requirements
    -e --editable             : value editable
    --no-editable             : flag
    --no-editable-package     : value
    -c --constraints --constraint : value constraints
    --overrides --override    : source    # an override can replace a package's source URL
    --excludes --exclude      : value
    -b --build-constraints --build-constraint : value build-constraints
    --extra                   : value
    --all-extras              : flag
    --cert                    : source    # replaces the trusted CA bundle (R1-r1-5)
    --group                   : value group
    --no-deps                 : flag
    --require-hashes          : flag
    --no-verify-hashes        : flag
    --system                  : target-flag environment
    --break-system-packages   : flag environment
    --no-break-system-packages : flag environment
    -t --target               : target environment
    --prefix                  : target environment
    --no-binary               : value source-build
    --only-binary             : value
    --python-version          : value resolution
    --python-platform         : value resolution
    --exact                   : flag
    --strict                  : flag
    --dry-run                 : flag
    --check                   : flag
    --output-format           : value
    --torch-backend           : source    # PyTorch's own index for the torch packages
    --user                    : target-flag environment
    -p --python               : target environment  # the environment packages go into
    """
)

ADD_ONLY = specs(
    """
    -r --requirements --requirement : value requirements
    -c --constraints --constraint : value constraints
    -m --marker               : value
    --dev                     : flag
    --optional                : value
    --group                   : value     # the group the package is added to (not read)
    --editable                : flag
    --raw --raw-sources       : flag
    --bounds                  : value
    --rev                     : value
    --tag                     : value
    --branch                  : value
    --lfs                     : flag
    --extra                   : value extra  # on every requirement added, -r files too
    --no-sync                 : flag
    --locked                  : flag
    --frozen                  : flag
    --active                  : target-flag
    --package                 : target workspace
    --script                  : target project  # syncs the script's own inline dependencies
    --workspace               : flag
    --no-workspace            : flag
    --no-install-project      : flag
    --no-install-workspace    : flag
    --no-install-local        : flag
    --no-install-package      : value
    --no-build-package        : value
    --no-binary               : flag source-build
    --no-binary-package       : value source-build
    --no-require-build-hashes : flag
    -p --python               : value     # the interpreter used to resolve and sync
    """
)

# Hidden in ``--help`` (clap ``hide = true``); none changes the package source or target.
HIDDEN = specs(
    """
    --python-preference       : value environment  # which interpreter --python finds
    --python-fetch --preview-features --preview-feature : value
    --variants-target         : value
    --allow-python-downloads  : flag environment
    --no-color --native-tls --no-native-tls : flag
    --no-system-certs --no-offline --preview --no-preview --isolated : flag
    --show-settings --no-installer-metadata : flag
    """
)
SHARED_HIDDEN = specs(
    """
    --no-upgrade --no-reinstall --build-isolation : flag
    --pre                     : flag resolution
    --no-compile-bytecode --no-compile --no-refresh : flag
    """
)
PIP_HIDDEN = specs(
    """
    --no-all-extras --deps --no-require-hashes --verify-hashes : flag
    --no-system               : flag environment
    --no-require-build-hashes --build --inexact --no-exact : flag
    --no-strict --disable-pip-version-check : flag
    """
)
ADD_HIDDEN = specs(
    """
    --no-editable-package --only-install-package : value
    --no-editable --no-locked --no-frozen --no-active --binary --build : flag
    --only-install-project --only-install-workspace --only-install-local : flag
    """
)

UV_GLOBAL = OptionTable("uv", "", merge(GLOBAL, HIDDEN, VERSION), SYNTAX)
UV_PIP = OptionTable("uv", "pip", merge(GLOBAL, HIDDEN), SYNTAX)
UV_PIP_INSTALL = OptionTable(
    "uv",
    "pip install",
    merge(PIP_INSTALL_ONLY, PIP_HIDDEN, SHARED, SHARED_HIDDEN, GLOBAL, HIDDEN),
    SYNTAX,
)
UV_ADD = OptionTable(
    "uv", "add", merge(ADD_ONLY, ADD_HIDDEN, SHARED, SHARED_HIDDEN, GLOBAL, HIDDEN), SYNTAX
)
