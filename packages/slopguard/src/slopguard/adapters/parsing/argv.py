"""Split installer argv into options and positionals without a shell (never ``shlex`` + eval)."""

from collections.abc import Sequence
from dataclasses import dataclass, field

from slopguard.domain.commands import program_name

__all__ = ["SplitArgs", "program_name", "split_args"]


@dataclass(frozen=True, slots=True)
class SplitArgs:
    positionals: tuple[str, ...]
    options: tuple[tuple[str, str | None], ...]
    after_terminator: tuple[str, ...] = field(default=())

    def values(self, *flags: str) -> tuple[str, ...]:
        return tuple(v for f, v in self.options if f in flags and v is not None)

    def has(self, *flags: str) -> bool:
        return any(f in flags for f, _ in self.options)


def _attached(token: str, value_options: frozenset[str]) -> tuple[str, str] | None:
    if token.startswith("--") and "=" in token:
        flag, value = token.split("=", 1)
        return flag, value
    short = token[:2]
    if not token.startswith("--") and len(token) > 2 and short in value_options:  # noqa: PLR2004
        return short, token[2:]
    return None


def split_args(args: Sequence[str], value_options: frozenset[str]) -> SplitArgs:
    positionals: list[str] = []
    options: list[tuple[str, str | None]] = []
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "--":
            return SplitArgs(tuple(positionals), tuple(options), tuple(args[index:]))
        if not arg.startswith("-") or arg == "-":
            positionals.append(arg)
        elif (attached := _attached(arg, value_options)) is not None:
            options.append(attached)
        elif arg in value_options and index < len(args):
            options.append((arg, args[index]))
            index += 1
        else:
            options.append((arg, None))
    return SplitArgs(tuple(positionals), tuple(options))
