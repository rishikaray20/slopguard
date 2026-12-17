"""npm, npx (``npm exec``/``npm x``), yarn and pnpm install-style commands, read with R1 tables.

Install verbs come from the verified npm alias list (``add, i, in, ins, inst, insta, instal,
install, isnt, isnta, isntal, isntall``). A bare install reads ``package.json``; ``npm ci``
reads the lockfile. For runners only the package being run is a requirement; the arguments
after it belong to the program. npx rewrites its arguments as bin/npx-cli.js does (npx.py)
and they are then read as ``npm exec`` reads them. An unknown option before the package may
swallow the next word as its value, so the package to run cannot be identified: that is
refused outright, even with allow-unknown.

nopt splits ``--flag=value`` in two and keeps the value only when the option's type takes it:
a Boolean flag takes ``true`` or ``false``, so ``npm install --save=pkg`` installs ``pkg``, and
a ``String`` option leaves a dashed value alone (``--tag=--registry=URL`` sets the registry).
The tokens are split the same way before they are read. ``--strict-ssl`` (true, npm's default)
changes nothing; only ``false`` is a package-source change.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from slopguard.adapters.commands.npx import npx_argv
from slopguard.adapters.commands.options import (
    Occurrence,
    OptionKind,
    OptionTable,
    ParsedArgs,
    Role,
    find_verb,
    option_issues,
    parse_options,
    takes_word,
)
from slopguard.adapters.commands.tables import npm, pnpm, yarn
from slopguard.adapters.parsing.argv import program_name
from slopguard.adapters.parsing.npm_spec import parse_npm_spec
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.package import Requirement, Source
from slopguard.ports.parsing import InstallRequest, IssueKind, ParseIssue

INSTALL_VERBS = frozenset(
    {"add", "i", "in", "ins", "inst", "insta", "instal", "install", "isnt", "isnta", "isntal",
     "isntall"}
)  # fmt: skip
CI_VERBS = frozenset({"ci", "clean-install", "ic", "install-clean", "isntall-clean"})
RUNNER_VERBS = frozenset({"exec", "x"})


@dataclass(frozen=True, slots=True)
class _Family:
    before: OptionTable  # options before the verb
    verbs: Mapping[str, tuple[str, OptionTable]]  # verb -> (kind, table)
    bare: OptionTable | None = None  # ``yarn`` alone installs


_NPM = _Family(
    npm.NPM_ANY,
    {
        **dict.fromkeys(INSTALL_VERBS, ("install", npm.NPM_INSTALL)),
        **dict.fromkeys(CI_VERBS, ("ci", npm.NPM_CI)),
        **dict.fromkeys(RUNNER_VERBS, ("run", npm.NPM_EXEC)),
    },
)
_YARN = _Family(
    yarn.YARN_ANY,
    {
        "add": ("install", yarn.YARN_ADD),
        "install": ("install", yarn.YARN_INSTALL),
        "dlx": ("run", yarn.YARN_DLX),
    },
    bare=yarn.YARN_INSTALL,
)
_PNPM = _Family(
    pnpm.PNPM_ANY,
    {
        "add": ("install", pnpm.PNPM_ADD),
        "install": ("install", pnpm.PNPM_INSTALL),
        "i": ("install", pnpm.PNPM_INSTALL),
        "dlx": ("run", pnpm.PNPM_DLX),
    },
)
FAMILIES = {"npm": _NPM, "yarn": _YARN, "pnpm": _PNPM}
RUNNERS = {"npx": npm.NPM_EXEC, "pnpx": pnpm.PNPM_DLX}  # npx: after npx_argv
TOOLS = frozenset({*FAMILIES, *RUNNERS})
# ``npm ci`` installs the lockfile; npm-shrinkwrap.json takes precedence over package-lock.json.
CI_FILES = ("package.json", "npm-shrinkwrap.json", "package-lock.json")
# Read when present by an install in a project (package.json plus the tool's lockfile): a bare
# install, and also ``npm install x``, which installs everything else the project lists too.
IMPLICIT = {
    "npm": ("package.json", "npm-shrinkwrap.json", "package-lock.json"),
    "yarn": ("package.json", "yarn.lock"),
    "pnpm": ("package.json", "pnpm-lock.yaml"),
}
PROJECT_DIR_ISSUE = "the install targets another project directory, which is not read"
WORKSPACE_ISSUE = "the install selects workspace members, which are not read"
UNIDENTIFIED_RUNNER = "unknown option before the package to run: the package cannot be identified"
# package-lock=false (or shrinkwrap=false): npm ignores the lockfiles (definitions.js:1518-1531);
# the resolver then resolves the project without them. ``npm ci`` always reads them (ci.js:43).
NO_LOCKFILE = "--package-lock=false"
LOCKFILE_UNKNOWN = "--package-lock and --shrinkwrap disagree: whether npm reads the lockfile"
_LOCKFILE_ON = frozenset({"--package-lock", "--shrinkwrap"})


@dataclass(frozen=True, slots=True)
class _Command:
    tool: str  # npm, yarn or pnpm: names the implicit files
    kind: str  # install, ci or run
    parsed: ParsedArgs


def _is_global(parsed: ParsedArgs) -> bool:
    found = [o for o in parsed.occurrences if o.spec.role is Role.GLOBAL]
    return any(o.value in {None, "true", "global"} for o in found)


def _split_flag_values(tokens: Sequence[str], table: OptionTable) -> list[str]:
    """Split ``--flag=value`` as nopt does when the flag does not take that value.

    nopt-lib ``parse``: the value becomes the next argument, which the option keeps only if it
    would take it there (``takes_word``); anything else is read as a package or option.
    """
    if not table.syntax.flag_values:
        return list(tokens)
    split: list[str] = []
    for index, arg in enumerate(tokens):
        if arg == "--":
            return [*split, *tokens[index:]]
        split += _split_one(arg, table)
    return split


def _split_one(token: str, table: OptionTable) -> list[str]:
    name, equals, value = token.partition("=")
    if not equals or not name.startswith("-"):
        return [token]
    if (spec := table.get(name)) is None and not name.startswith("--"):
        name = "-" + name  # nopt: ``-save=x`` is ``--save=x``
        spec = table.get(name)
    if spec is None or takes_word(spec, value):
        return [token]
    return [name, value]


def _strict_ssl_default(occurrence: Occurrence) -> bool:
    """``--strict-ssl`` that leaves npm's default (true) in place."""
    names = occurrence.spec.names
    if "--strict-ssl" in names:
        return occurrence.value != "false"
    return "--no-strict-ssl" in names and occurrence.value == "false"


def _source_changes(parsed: ParsedArgs) -> ParsedArgs:
    """Drop options that set a package-source setting to npm's own default."""
    kept = tuple(o for o in parsed.occurrences if not _strict_ssl_default(o))
    return replace(parsed, occurrences=kept)


def _family_command(program: str, rest: list[str]) -> _Command | None:
    family = FAMILIES[program]
    rest = _split_flag_values(rest, family.before)
    index, _ = find_verb(rest, family.before)
    if index is None:
        no_words = not any(not t.startswith("-") for t in rest)
        if family.bare is None or not no_words:
            return None
        return _Command(program, "install", parse_options(rest, family.bare))
    found = family.verbs.get(rest[index])
    if found is None:
        return None
    kind, table = found
    parsed = parse_options([*rest[:index], *rest[index + 1 :]], table)
    if _swallowed(rest[:index], rest[index + 1 :], parsed, table):
        return None  # an option before the verb took a word after it: refused, not guessed
    return _Command(program, kind, parsed)


def _swallowed(before: list[str], after: list[str], joined: ParsedArgs, table: OptionTable) -> bool:
    """Whether reading both sides as one list gave a word after the verb to an earlier option.

    npm reads its options before the verb on their own; joining the two sides would let an
    option there (``--no-loglevel``, ``--save``) take the first package after the verb, which
    would then go unchecked (R1 conformance re-check).
    """
    alone = [*parse_options(before, table).positionals, *parse_options(after, table).positionals]
    return list(joined.positionals) != alone


def _command(argv: Sequence[str]) -> _Command | None:
    if not argv or (program := program_name(argv[0])) not in TOOLS:
        return None
    if program in RUNNERS:
        tool = "pnpm" if program == "pnpx" else "npm"
        return _Command(tool, "run", _runner_args(program, list(argv[1:])))
    return _family_command(program, list(argv[1:]))


def _runner_args(program: str, rest: list[str]) -> ParsedArgs:
    """Read npx/pnpx options; unknown ones make the package to run ambiguous (refused)."""
    table = RUNNERS[program]
    rest, removed = npx_argv(rest) if program == "npx" else (rest, [])
    parsed = parse_options(_split_flag_values(rest, table), table)
    issues = tuple(
        ParseIssue(i.location, UNIDENTIFIED_RUNNER, IssueKind.FORBIDDEN_OPTION)
        if i.kind is IssueKind.UNKNOWN_OPTION
        else i
        for i in parsed.issues
    )
    return replace(parsed, issues=(*removed, *issues))


def _describer(parsed: ParsedArgs) -> Callable[[Occurrence], ParseIssue | None]:
    global_install = _is_global(parsed)

    def describe(occurrence: Occurrence) -> ParseIssue | None:
        if occurrence.spec.kind is not OptionKind.TARGET:
            return None
        if occurrence.spec.role is Role.PROJECT and not global_install:
            return ParseIssue("argv", f"{PROJECT_DIR_ISSUE} ({occurrence.typed})")
        if occurrence.spec.role is Role.WORKSPACE:
            return ParseIssue("argv", f"{WORKSPACE_ISSUE} ({occurrence.typed})")
        return None

    return describe


def _runner_specs(parsed: ParsedArgs) -> tuple[str, ...]:
    explicit = parsed.values(Role.PACKAGE)
    if explicit:
        return explicit
    return (parsed.positionals[:1] or parsed.after_terminator[:1])[:1]


def _specs(command: _Command) -> tuple[tuple[str, ...], list[ParseIssue]]:
    """Return the package specs a command installs, plus issues about the command itself."""
    parsed = command.parsed
    if command.kind == "ci":
        return (), []
    if command.kind != "run":  # npm, yarn and pnpm install names given after "--" as well
        return (*parsed.positionals, *parsed.after_terminator), []
    specs = _runner_specs(parsed)
    issues = [] if specs else [ParseIssue("argv", "no package to run was found")]
    return specs, issues


def _lockfile_on(occurrence: Occurrence) -> bool:
    """nopt: ``--no-x true`` is false and ``--no-x false`` true (nopt-lib.js:363-375)."""
    return (occurrence.spec.names[-1] in _LOCKFILE_ON) != (occurrence.value == "false")


def _resolution(command: _Command) -> tuple[tuple[str, ...], list[ParseIssue]]:
    """Options that change what npm resolves, as the resolver takes them, and conflicts."""
    found = [o for o in command.parsed.occurrences if o.spec.role is Role.RESOLUTION]
    values = tuple(f"{o.spec.names[-1]}={o.value or ''}" for o in found if o.spec.takes_value)
    lockfile, issues = _lockfile(command.kind, [o for o in found if not o.spec.takes_value])
    return (*values, *lockfile), issues


def _lockfile(kind: str, found: Sequence[Occurrence]) -> tuple[tuple[str, ...], list[ParseIssue]]:
    """``NO_LOCKFILE`` when the install ignores the lockfiles; an issue when that is unclear."""
    settings = {_lockfile_on(o) for o in found}
    if kind != "install" or settings <= {True}:
        return (), []
    if settings == {False}:
        return (NO_LOCKFILE,), []
    return (), [ParseIssue("argv", LOCKFILE_UNKNOWN)]


def _implicit(command: _Command) -> tuple[str, ...]:
    if command.kind == "ci":
        return CI_FILES
    local = command.kind == "install" and not _is_global(command.parsed)
    return IMPLICIT[command.tool] if local else ()


class NpmCommandParser:
    """Implements InstallCommandParser for the JavaScript installers."""

    def __init__(self, npm_ecosystem: Ecosystem, pypi: Ecosystem) -> None:
        self._npm = npm_ecosystem
        self._pypi = pypi

    def parse(self, argv: Sequence[str]) -> InstallRequest | None:
        command = _command(argv)
        if command is None:
            return None
        specs, issues = _specs(command)
        requirements, bad = self._parse_specs(specs)
        options = _source_changes(command.parsed)
        resolution, conflicts = _resolution(command)
        issues += [*bad, *conflicts, *option_issues(options, _describer(command.parsed))]
        return InstallRequest(
            program_name(argv[0]),
            self._npm.id,
            requirements,
            (),
            tuple(issues),
            optional_manifests=_implicit(command),
            resolver_options=resolution,
        )

    def _parse_specs(
        self, specs: Sequence[str]
    ) -> tuple[tuple[Requirement, ...], list[ParseIssue]]:
        parsed = [parse_npm_spec(s, Source.INSTALL_COMMAND, self._npm, self._pypi) for s in specs]
        issues = [p for p in parsed if isinstance(p, ParseIssue)]
        return tuple(p for p in parsed if not isinstance(p, ParseIssue)), issues
