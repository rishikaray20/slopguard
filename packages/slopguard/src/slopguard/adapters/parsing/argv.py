"""Split installer argv into options and positionals without a shell (never ``shlex`` + eval)."""

from collections.abc import Sequence
from dataclasses import dataclass, field

from slopguard.domain.commands import program_name

__all__ = ["SplitArgs", "expand_combined", "program_name", "split_args", "verb_index"]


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


def verb_index(args: Sequence[str], value_options: frozenset[str]) -> int | None:
    """Return the index of the first positional (the subcommand), skipping leading options.

    ``pip -v install x`` and ``npm --prefix p install x`` put global options before the verb.
    A known value option consumes the next token; ``--`` or running out of tokens gives None.
    """
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--":
            return None
        if not arg.startswith("-") or arg == "-":
            return index
        attached = _attached(arg, value_options) is not None
        index += 2 if arg in value_options and not attached else 1
    return None


def expand_combined(args: Sequence[str], value_options: frozenset[str]) -> list[str]:
    """Expand POSIX-style combined short flags: ``-Ur req.txt`` -> ``-U -r req.txt``.

    The first letter whose flag takes a value ends the group; the rest is its attached value
    (``-qrreq.txt`` -> ``-q -r req.txt``). Long options, ``--`` and everything after it, and
    tokens that are not ``-`` plus letters, pass through unchanged.
    """
    out: list[str] = []
    for position, arg in enumerate(args):
        if arg == "--":
            return [*out, *args[position:]]
        out.extend(_expand_one(arg, value_options))
    return out


def _combined(arg: str, value_options: frozenset[str]) -> bool:
    single_dash = arg.startswith("-") and not arg.startswith("--")
    return single_dash and len(arg) > 2 and arg[1].isalpha() and arg[:2] not in value_options  # noqa: PLR2004


def _expand_one(arg: str, value_options: frozenset[str]) -> list[str]:
    if not _combined(arg, value_options):
        return [arg]
    flags: list[str] = []
    for offset, letter in enumerate(arg[1:], start=1):
        flag = f"-{letter}"
        if flag in value_options:
            rest = arg[offset + 1 :]
            return [*flags, flag, *([rest] if rest else [])]
        if not letter.isalpha():
            return [arg]
        flags.append(flag)
    return flags
