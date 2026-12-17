"""npx's own pre-scan (npm 11.9.0 bin/npx-cli.js:64-123), done before ``npm exec`` reads argv.

npx walks the options before the first positional: it rewrites ``-p`` to ``--package``,
``--shell`` to ``--script-shell`` and ``--no-install`` to ``--yes=false``, expands shorthands,
drops removed options (``-n``, ``--npm``, ``--node-arg``, ...) together with the word after
one that took a value, and steps over the word after any option that is not a switch (a key
whose type has Boolean) unless that word starts with ``-``. The first word it does not step
over is the package: it puts ``--`` before it. ``npm exec`` (nopt) then reads the result, and
the word it runs is the first positional nopt sees, so ``npx --yes true x`` runs ``true`` and
``npx --browser a x`` runs ``a`` (``--browser`` takes the ``--`` as its value).

A removed option is refused here (FORBIDDEN_OPTION): npx would drop the word after it.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from slopguard.adapters.commands.tables import npm
from slopguard.ports.parsing import IssueKind, ParseIssue

REMOVED = "npx drops this removed option and the word after it"
_DASHES = re.compile(r"^-+")


@dataclass
class _Scan:
    args: list[str]
    issues: list[ParseIssue] = field(default_factory=list)

    def after(self, index: int) -> str | None:
        return self.args[index + 1] if index + 1 < len(self.args) else None


def npx_argv(tokens: Sequence[str]) -> tuple[list[str], list[ParseIssue]]:
    """Return the arguments ``npm exec`` receives from npx, and issues for removed options."""
    scan = _Scan(list(tokens))
    index = 0
    while index < len(scan.args) and scan.args[index] != "--":
        if not scan.args[index].startswith("-"):
            scan.args.insert(index, "--")  # npx-cli.js:118-121
            break
        index = _option(scan, index)
    return scan.args, scan.issues


def _option(scan: _Scan, index: int) -> int:
    """Read the option at ``index`` as npx does; return the index of the next one to read."""
    key, eq, value = _DASHES.sub("", scan.args[index]).partition("=")
    if _expand(scan, index, key, value if eq else None):
        return index  # read the expansion again
    if key in npm.NPX_REMOVED:
        return _drop(scan, index, key, has_value=bool(eq))
    if not eq and _steps_over(key, scan.after(index)):
        index += 1
    return index + 1


def _expand(scan: _Scan, index: int, key: str, value: str | None) -> bool:
    """Rewrite ``-p``, ``--shell``, ``--no-install`` in place, or expand a shorthand (True)."""
    if key in npm.NPX_REWRITES:
        rewritten = npm.NPX_REWRITES[key]
        keep = value is not None and key != "no-install"
        scan.args[index] = f"{rewritten}={value}" if keep else rewritten
        return False
    if key in npm.SHORTHANDS and key not in npm.NPX_REMOVED:
        scan.args[index : index + 1] = [*npm.SHORTHANDS[key], *([] if value is None else [value])]
        return True
    return False


def _drop(scan: _Scan, index: int, key: str, *, has_value: bool) -> int:
    """Drop a removed option, and the word after it when npx took that as its value."""
    scan.issues.append(ParseIssue("argv", f"{REMOVED}: --{key[:60]}", IssueKind.FORBIDDEN_OPTION))
    del scan.args[index]
    if not has_value and _steps_over(key, scan.args[index] if index < len(scan.args) else None):
        del scan.args[index]
    return index


def _steps_over(key: str, following: str | None) -> bool:
    """npx-cli.js:108-109: whether the word after option ``key`` is taken as its value."""
    if key in npm.NPX_SWITCHES:
        return False
    return key in npm.NPX_VALUE_KEYS or following is None or not following.startswith("-")


__all__ = ["REMOVED", "npx_argv"]
