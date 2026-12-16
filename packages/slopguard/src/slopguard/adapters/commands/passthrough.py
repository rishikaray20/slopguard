"""Commands the install wrapper may hand over unchecked (fail closed for everything else).

When no install parser recognises a command, it is either something that fetches no packages
(``pip list``, ``npm run build``) or an install path slopguard does not model
(``pip download``, ``npm create``, ``yarn global add``, ``uv tool install``, ``uv sync``).
Only the first kind may pass. Anything not listed here is refused, so new or unusual install
verbs never slip through unchecked.
"""

from collections.abc import Mapping, Sequence

from slopguard.adapters.parsing.argv import program_name

# Only as the sole argument: ``pip -v install x`` is a verbose install, not a version query.
_PY_INFO = frozenset({"-h", "--help", "-V", "--version"})
_JS_INFO = frozenset({"-h", "--help", "-v", "--version"})
INFO_FLAGS: Mapping[str, frozenset[str]] = {
    "pip": _PY_INFO,
    "uv": _PY_INFO,
    "npm": _JS_INFO,
    "yarn": _JS_INFO,
    "pnpm": _JS_INFO,
}
# No config/get/set: ``npm config set registry`` or ``pip config set global.index-url`` changes
# where later installs fetch from.
_NPM_LIKE = frozenset(
    {"ls", "list", "ll", "la", "view", "info", "show", "help", "outdated", "why", "explain",
     "run", "run-script", "test", "start", "stop", "restart", "whoami", "search", "prefix",
     "root", "bin"}
)  # fmt: skip
SAFE_VERBS: Mapping[str, frozenset[str]] = {
    "pip": frozenset(
        {
            "list",
            "show",
            "freeze",
            "check",
            "cache",
            "debug",
            "hash",
            "help",
            "inspect",
            "uninstall",
            "completion",
        }
    ),
    "uv": frozenset({"help", "cache"}),  # not "version": ``uv version --bump`` syncs
    "npm": _NPM_LIKE,
    "yarn": _NPM_LIKE,
    "pnpm": _NPM_LIKE,
}
SAFE_UV_PIP = frozenset({"list", "show", "freeze", "check", "uninstall", "tree"})


def _tool(program: str) -> str:
    name = program_name(program)
    return "pip" if name.startswith("pip") else name


def is_known_safe(argv: Sequence[str]) -> bool:
    """Return True only for commands known not to download or install packages."""
    if not argv:
        return False
    tool, rest = _tool(argv[0]), list(argv[1:])
    if not rest:
        return tool == "pip"  # bare pip prints usage; bare npm/yarn/pnpm/uv are parsed or refused
    verb = rest[0]
    if len(rest) == 1 and verb in INFO_FLAGS.get(tool, frozenset()):
        return True
    if tool == "uv" and verb == "pip":
        return len(rest) > 1 and rest[1] in SAFE_UV_PIP
    return verb in SAFE_VERBS.get(tool, frozenset())
