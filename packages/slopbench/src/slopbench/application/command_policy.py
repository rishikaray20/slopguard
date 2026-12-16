"""Allow-list for model-proposed commands and paths (section 2.3).

Commands arrive as text from an untrusted model. They are split with POSIX rules (no shell,
no expansion), and the program must be on the allow-list. Shell syntax is refused rather than
passed through, so the agent is told plainly that pipes and redirects do not exist here.
"""

import shlex
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from slopguard.domain.commands import program_name
from slopguard.domain.text import has_unsafe_characters

ALLOWED_PROGRAMS = frozenset(
    {"pip", "pip3", "python", "python3", "uv", "npm", "npx", "yarn", "pnpm", "ls", "cat", "mkdir",
     "echo", "pwd", "node", "pytest"}
)  # fmt: skip
SHELL_TOKENS = frozenset({"|", "||", "&&", ";", ">", ">>", "<", "&", "$(", "`"})
MAX_COMMAND_LENGTH = 4096
MAX_ARGS = 64
MAX_PATH_LENGTH = 255


@dataclass(frozen=True, slots=True)
class Verdict:
    argv: tuple[str, ...]
    reason: str = ""

    @property
    def allowed(self) -> bool:
        return not self.reason


def _refuse(reason: str) -> Verdict:
    return Verdict((), reason)


def check_command(command: str) -> Verdict:
    if not command.strip() or len(command) > MAX_COMMAND_LENGTH or has_unsafe_characters(command):
        return _refuse("command is empty, too long or contains control characters")
    try:
        argv = shlex.split(command, posix=True)
    except ValueError:
        return _refuse("unbalanced quotes")
    return check_argv(argv)


def _is_shell_token(token: str) -> bool:
    return token in SHELL_TOKENS or "$(" in token or "`" in token


def check_argv(argv: Sequence[str]) -> Verdict:
    if not argv or len(argv) > MAX_ARGS:
        return _refuse("no command or too many arguments")
    if any(_is_shell_token(token) for token in argv):
        return _refuse("shell operators are not supported (no pipes, redirects or chaining)")
    if "/" in argv[0] or "\\" in argv[0]:
        return _refuse("run programs by name, not by path")
    if program_name(argv[0]) not in ALLOWED_PROGRAMS:
        return _refuse(f"program not allowed; allowed: {', '.join(sorted(ALLOWED_PROGRAMS))}")
    return Verdict(tuple(argv))


def check_path(path: str) -> str | None:
    """Return a normalised workspace-relative path, or None if it escapes the workspace."""
    if not path or len(path) > MAX_PATH_LENGTH or has_unsafe_characters(path) or "\\" in path:
        return None
    pure = PurePosixPath(path)
    if pure.is_absolute() or any(part in {"..", ""} for part in pure.parts):
        return None
    return pure.as_posix()
