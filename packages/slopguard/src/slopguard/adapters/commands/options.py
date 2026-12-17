"""Default-deny option tables and the one parser that reads installer argv with them (R1).

Every option an installer documents for a verb is listed in a table built from the tool's own
``--help`` output (fixtures under docs/verification/fixtures/option-tables/, diffed by a test).
Each option is classified once:

* ``harmless``: a flag that does not change what is fetched or from where;
* ``takes-a-value``: like harmless, but it consumes a value; ``role`` says when the value is
  something the check must read (a requirements file, a package spec, a dependency group);
* ``changes-package-source``: an index, registry, find-links location or config file;
* ``changes-target``: an install location, or (role ``project``/``workspace``) another
  project or workspace member whose files the fast parse does not read;
* ``forbidden``: never passed through (``npm exec --call`` runs an arbitrary shell command).

An option the table does not know is an ``UNKNOWN_OPTION`` issue: the wrapper refuses it
unless the user passed ``--slopguard-allow-unknown``. Parsing then goes on with the option
read as a flag, so the next token is checked as a package (the safe direction).
"""

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum

from slopguard.ports.parsing import IssueKind, ParseIssue


class OptionKind(StrEnum):
    HARMLESS = "harmless"
    VALUE = "takes-a-value"
    SOURCE = "changes-package-source"
    TARGET = "changes-target"
    FORBIDDEN = "forbidden"


class Role(StrEnum):
    """What an option's value means to the check."""

    NONE = "none"
    REQUIREMENTS = "requirements"  # a requirements file to read and check
    CONSTRAINTS = "constraints"  # a constraints file: read for options, adds no names
    BUILD_CONSTRAINTS = "build-constraints"  # like constraints, but only for build deps
    RESOLUTION = "resolution"  # changes what the tool resolves: passed on to the resolver
    SOURCE_BUILD = "source-build"  # forces source builds (``--no-binary``): not checkable
    EDITABLE = "editable"  # a local path or URL installed in editable mode
    PACKAGE = "package"  # a package spec (npm exec --package)
    GROUP = "group"  # a dependency group, ``[path:]name``
    PROJECT = "project"  # the tool works on another project (uv --directory, npm --prefix)
    WORKSPACE = "workspace"  # selects workspace members
    GLOBAL = "global"  # a global install: no project is read
    INPUT = "input"  # requirements from a format the fast parse does not read (PEP 723)
    ENVIRONMENT = "environment"  # picks the environment installed into (uv ``--python``)
    EXTRA = "extra"  # an extra enabled on the requirements being added (uv add --extra)


class Abbreviation(StrEnum):
    NONE = "none"  # clap, nopt for unknown names: the exact name or nothing
    UNIQUE_PREFIX = "unique-prefix"  # optparse: a unique prefix of a long option
    # nopt expands a unique prefix of any config name; slopguard does not model that and
    # refuses every prefix of a known name, even with --slopguard-allow-unknown.
    REFUSED = "refused"


@dataclass(frozen=True, slots=True)
class OptionSpec:
    names: tuple[str, ...]
    kind: OptionKind
    takes_value: bool
    role: Role = Role.NONE
    # A flag that may still take one of these words as its value (nopt: ``--color always``).
    optional_values: frozenset[str] = frozenset()
    # nopt, ``String`` type: a following ``-x``/``--x`` is not taken as the value (it is "").
    no_dash_value: bool = False
    # nopt, a flag whose type list has ``String`` (``--browser``, ``--no-browser``): it also takes
    # any following word that does not start with ``-x`` (``--x`` and ``--`` included).
    optional_string: bool = False
    # nopt, a flag whose type list has ``Number`` (``--no-depth``): it also takes a number.
    optional_number: bool = False


@dataclass(frozen=True, slots=True)
class Syntax:
    """How a tool's own parser reads options (verified per tool in option-tables.md)."""

    abbreviation: Abbreviation = Abbreviation.NONE
    combined_short: bool = True  # ``-qq``, ``-Ur file``
    short_attached_value: bool = True  # ``-rfile``
    short_equals_strip: bool = False  # clap: ``-r=file`` is ``-r file``; optparse keeps ``=file``
    single_dash_long: bool = False  # nopt: ``-registry=URL`` is ``--registry=URL``
    flag_values: bool = False  # nopt: ``--save=false`` is accepted for a flag
    stop_at_positional: bool = False  # runners: options after the package belong to it


@dataclass(frozen=True, slots=True)
class OptionTable:
    tool: str
    verb: str
    specs: tuple[OptionSpec, ...]
    syntax: Syntax = Syntax()
    # Names that are classified by pattern even when unknown (npm ``--@scope:registry``).
    patterns: tuple[tuple[re.Pattern[str], OptionSpec], ...] = ()
    _by_name: Mapping[str, OptionSpec] = field(default_factory=dict, compare=False, repr=False)

    def __post_init__(self) -> None:
        index = {name: spec for spec in self.specs for name in spec.names}
        if len(index) != sum(len(s.names) for s in self.specs):
            msg = f"{self.tool} {self.verb}: an option name is listed twice"
            raise ValueError(msg)
        object.__setattr__(self, "_by_name", index)

    @property
    def names(self) -> frozenset[str]:
        return frozenset(self._by_name)

    def get(self, name: str) -> OptionSpec | None:
        return self._by_name.get(name)

    def match_pattern(self, name: str) -> OptionSpec | None:
        return next((spec for rx, spec in self.patterns if rx.search(name)), None)

    def expand(self, name: str) -> tuple[str | None, bool]:
        """Return (full name, ambiguous) for a long option, applying the tool's abbreviations."""
        if name in self._by_name:
            return name, False
        candidates = self._longer(name)
        if self.syntax.abbreviation is Abbreviation.UNIQUE_PREFIX:
            unique = len(candidates) == 1
            return (candidates[0] if unique else None), len(candidates) > 1
        # REFUSED reports every prefix of a known name; NONE expands nothing.
        return None, self.syntax.abbreviation is Abbreviation.REFUSED and bool(candidates)

    def _longer(self, name: str) -> list[str]:
        """Long option names that ``name`` (itself a long option) abbreviates."""
        if not name.startswith("--") or len(name) <= len("--"):
            return []
        return [n for n in self._by_name if n.startswith("--") and n.startswith(name)]


_KINDS = {
    "flag": (OptionKind.HARMLESS, False),
    "value": (OptionKind.VALUE, True),
    "source": (OptionKind.SOURCE, True),
    "source-flag": (OptionKind.SOURCE, False),
    "target": (OptionKind.TARGET, True),
    "target-flag": (OptionKind.TARGET, False),
    "forbidden": (OptionKind.FORBIDDEN, True),
    "forbidden-flag": (OptionKind.FORBIDDEN, False),
}


_MARKS = frozenset({"nodash", "+string", "+number"})


def _spec(line: str) -> OptionSpec:
    names, _, rest = line.partition(":")
    kind_word, *words = rest.split()
    kind, takes_value = _KINDS[kind_word]
    optional = [w.removeprefix("optional=") for w in words if w.startswith("optional=")]
    roles = [Role(w) for w in words if not w.startswith("optional=") and w not in _MARKS]
    return OptionSpec(
        tuple(names.split()),
        kind,
        takes_value,
        roles[0] if roles else Role.NONE,
        frozenset(v for word in optional for v in word.split(",")),
        no_dash_value="nodash" in words,
        optional_string="+string" in words,
        optional_number="+number" in words,
    )


def specs(text: str) -> tuple[OptionSpec, ...]:
    """Read the compact table format: ``names... : kind [role]`` per line, ``#`` comments.

    ``kind`` is one of flag, value, source, source-flag, target, target-flag, forbidden,
    forbidden-flag; an optional role names a ``Role`` value, ``optional=a,b`` lists the
    words a flag may still take as its value, ``+string`` and ``+number`` let a flag also take
    any word not starting ``-x`` or a number (nopt type lists with ``String`` or ``Number``),
    and ``nodash`` marks a value option that leaves a following option alone (nopt ``String``).
    """
    lines = (raw.split("#", 1)[0].strip() for raw in text.splitlines())
    return tuple(_spec(line) for line in lines if line)


def merge(*groups: Iterable[OptionSpec]) -> tuple[OptionSpec, ...]:
    """Concatenate spec groups; a later group may not redefine a name (checked by the table)."""
    return tuple(spec for group in groups for spec in group)


@dataclass(frozen=True, slots=True)
class Occurrence:
    spec: OptionSpec
    typed: str  # the option as written (after expansion), for messages
    value: str | None


@dataclass(frozen=True, slots=True)
class ParsedArgs:
    positionals: tuple[str, ...]
    occurrences: tuple[Occurrence, ...]
    after_terminator: tuple[str, ...] = ()
    rest: tuple[str, ...] = ()  # runner: arguments that belong to the program being run
    issues: tuple[ParseIssue, ...] = ()

    def values(self, role: Role) -> tuple[str, ...]:
        return tuple(o.value for o in self.occurrences if o.spec.role is role and o.value)


UNKNOWN = "option not in slopguard's table for this command"
AMBIGUOUS = "abbreviated option matches several options"
MISSING_VALUE = "option needs a value"
FLAG_WITH_VALUE = "option does not take a value"
UNREAD_INPUT = "reads requirements in a format the fast check does not read"
ABBREVIATED = "abbreviated option; write the option name in full"


def _unknown(typed: str, message: str = UNKNOWN) -> ParseIssue:
    return ParseIssue("argv", f"{message}: {typed[:60]}", IssueKind.UNKNOWN_OPTION)


@dataclass
class _Cursor:
    tokens: Sequence[str]
    table: OptionTable
    index: int = 0
    occurrences: list[Occurrence] = field(default_factory=list)
    issues: list[ParseIssue] = field(default_factory=list)

    def take(self) -> str | None:
        if self.index >= len(self.tokens):
            return None
        token = self.tokens[self.index]
        self.index += 1
        return token

    def add(self, spec: OptionSpec, typed: str, value: str | None) -> None:
        self.occurrences.append(Occurrence(spec, typed, value))

    def unknown(self, typed: str, message: str = UNKNOWN) -> None:
        pattern = self.table.match_pattern(typed.lstrip("-"))
        if pattern is not None:  # still classified, so allow-unknown cannot hide a registry
            self.add(pattern, typed, None)
        self.issues.append(_unknown(typed, message))


# nopt: a boolean option also takes a following "true" or "false" as its value.
_BOOLEAN_WORDS = frozenset({"true", "false"})
_DASHED = re.compile(r"^-{1,2}[^-]")
_SINGLE_DASHED = re.compile(r"^-[^-]")
_LONG_DASHED = re.compile(r"^-{2,}[^-]")
# What JavaScript's Number() reads as a number (after trimming); "" is 0.
_JS_NUMBER = re.compile(
    r"[+-]?(?:Infinity|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)"
    r"|0[xX][\da-fA-F]+|0[oO][0-7]+|0[bB][01]+|"
)


def takes_word(spec: OptionSpec, word: str) -> bool:
    """nopt: whether ``--name word`` gives ``word`` to the option (nopt-lib.js ``parse``).

    A value option takes it, except that a ``String`` one leaves ``-x``/``--x`` alone. A flag
    (nopt's Boolean branch, which every ``--no-<key>`` takes) keeps ``true``, ``false`` and
    its listed words, a number when its type list has ``Number`` (not ``--x``), and any word
    not starting ``-x`` when the list has ``String``.
    """
    if spec.takes_value:
        return not (spec.no_dash_value and _DASHED.match(word))
    if word in _BOOLEAN_WORDS or word in spec.optional_values:
        return True
    number = _JS_NUMBER.fullmatch(word.strip()) is not None and not _LONG_DASHED.match(word)
    if spec.optional_number and number:
        return True
    return spec.optional_string and not _SINGLE_DASHED.match(word)


def _flag(cursor: _Cursor, spec: OptionSpec, typed: str, attached: str | None) -> None:
    syntax = cursor.table.syntax
    if attached is not None and not syntax.flag_values:
        cursor.issues.append(_unknown(typed, FLAG_WITH_VALUE))
    upcoming = cursor.tokens[cursor.index] if cursor.index < len(cursor.tokens) else None
    value = attached
    if attached is None and syntax.flag_values and upcoming is not None:
        value = cursor.take() if takes_word(spec, upcoming) else None
    cursor.add(spec, typed, value if syntax.flag_values else None)  # nopt: ``--x false``


def _next_value(cursor: _Cursor, spec: OptionSpec) -> str | None:
    """Take the next token as the value, except where nopt leaves it alone and uses ``""``."""
    upcoming = cursor.tokens[cursor.index] if cursor.index < len(cursor.tokens) else None
    if upcoming is not None and not takes_word(spec, upcoming):
        return ""
    if upcoming == "--" and cursor.table.syntax.flag_values:  # nopt: the value is true
        return "true"
    return cursor.take()


def _value_for(cursor: _Cursor, spec: OptionSpec, typed: str, attached: str | None) -> None:
    if not spec.takes_value:
        _flag(cursor, spec, typed, attached)
        return
    value = attached if attached is not None else _next_value(cursor, spec)
    if value is None:
        cursor.issues.append(ParseIssue("argv", f"{MISSING_VALUE}: {typed}"))
    cursor.add(spec, typed, value)


def _long(cursor: _Cursor, token: str) -> None:
    name, eq, value = token.partition("=")
    full, ambiguous = cursor.table.expand(name)
    spec = cursor.table.get(full) if full else None
    if spec is None and ambiguous and cursor.table.syntax.abbreviation is Abbreviation.REFUSED:
        cursor.issues.append(
            ParseIssue("argv", f"{ABBREVIATED}: {name[:60]}", IssueKind.FORBIDDEN_OPTION)
        )
        return
    if spec is None:
        cursor.unknown(name, AMBIGUOUS if ambiguous else UNKNOWN)
        return
    _value_for(cursor, spec, full or name, value if eq else None)


_SHORT = len("-x")


def _long_like(cursor: _Cursor, long_form: str) -> bool:
    """Nopt reads ``-name`` as ``--name`` when ``name`` is a config name or abbreviates one."""
    full, abbreviated = cursor.table.expand(long_form)
    return full is not None or abbreviated


def _short(cursor: _Cursor, token: str) -> None:
    """``-x``, ``-xVALUE``, ``-abc`` (combined flags) and nopt's ``-long=value``."""
    long_form = "-" + token.partition("=")[0]
    if (
        cursor.table.syntax.single_dash_long
        and len(token) > _SHORT
        and _long_like(cursor, long_form)
    ):
        _long(cursor, "-" + token)
        return
    spec = cursor.table.get(token[:2])
    if spec is None:
        cursor.unknown(token.partition("=")[0])
    elif len(token) == _SHORT:
        _value_for(cursor, spec, token, None)
    else:
        _short_with_tail(cursor, spec, token)


def _short_with_tail(cursor: _Cursor, spec: OptionSpec, token: str) -> None:
    syntax, tail = cursor.table.syntax, token[2:]
    if spec.takes_value and syntax.short_attached_value:
        value = tail.removeprefix("=") if syntax.short_equals_strip else tail
        _value_for(cursor, spec, token[:2], value)
    elif not spec.takes_value and syntax.combined_short and tail[:1].isalpha():
        cursor.add(spec, token[:2], None)
        _short(cursor, "-" + tail)
    else:
        cursor.unknown(token.partition("=")[0])


def parse_options(tokens: Sequence[str], table: OptionTable) -> ParsedArgs:
    """Read ``tokens`` (the arguments after the verb) with ``table``; never raises."""
    cursor = _Cursor(tokens, table)
    positionals: list[str] = []
    while (arg := cursor.take()) is not None:
        if arg == "--":
            rest = tuple(tokens[cursor.index :])
            return _done(cursor, positionals, after=rest)
        if not arg.startswith("-") or arg == "-":
            positionals.append(arg)
            if table.syntax.stop_at_positional:
                return _done(cursor, positionals, rest=tuple(tokens[cursor.index :]))
        elif arg.startswith("--"):
            _long(cursor, arg)
        else:
            _short(cursor, arg)
    return _done(cursor, positionals)


def _done(
    cursor: _Cursor,
    positionals: list[str],
    after: tuple[str, ...] = (),
    rest: tuple[str, ...] = (),
) -> ParsedArgs:
    return ParsedArgs(
        tuple(positionals), tuple(cursor.occurrences), after, rest, tuple(cursor.issues)
    )


def find_verb(tokens: Sequence[str], table: OptionTable) -> tuple[int | None, ParsedArgs]:
    """Return the index of the first positional (the verb) and the options before it."""
    head = parse_options(tokens, OptionTable(table.tool, table.verb, table.specs, _stopping(table)))
    if not head.positionals:
        return None, head
    return len(tokens) - len(head.rest) - 1, head


def _stopping(table: OptionTable) -> Syntax:
    return replace(table.syntax, stop_at_positional=True)


def option_issues(
    parsed: ParsedArgs, describe: Callable[[Occurrence], ParseIssue | None]
) -> list[ParseIssue]:
    """Turn classified occurrences into issues: sources, forbidden options, other targets."""
    issues = list(parsed.issues)
    for occurrence in parsed.occurrences:
        if occurrence.spec.kind is OptionKind.SOURCE:
            issues.append(source_issue(occurrence.typed))
        elif occurrence.spec.kind is OptionKind.FORBIDDEN:
            issues.append(
                ParseIssue(
                    "argv",
                    f"{occurrence.typed} is not allowed through slopguard",
                    IssueKind.FORBIDDEN_OPTION,
                )
            )
        elif occurrence.spec.role is Role.INPUT:
            issues.append(ParseIssue("argv", f"{occurrence.typed} {UNREAD_INPUT}"))
        elif (issue := describe(occurrence)) is not None:
            issues.append(issue)
    return issues


def source_issue(where: str) -> ParseIssue:
    return ParseIssue(
        "argv",
        f"{where[:60]} sets a package index or registry other than the public default",
        IssueKind.SOURCE,
    )


__all__ = [
    "AMBIGUOUS",
    "UNKNOWN",
    "Abbreviation",
    "Occurrence",
    "OptionKind",
    "OptionSpec",
    "OptionTable",
    "ParsedArgs",
    "Role",
    "Syntax",
    "find_verb",
    "merge",
    "option_issues",
    "parse_options",
    "source_issue",
    "specs",
    "takes_word",
]
