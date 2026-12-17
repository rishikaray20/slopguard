"""npm, npx (``npm exec``/``npm x``), yarn and pnpm install-style commands, read with R1 tables.

Install verbs come from the verified npm alias list (``add, i, in, ins, inst, insta, instal,
install, isnt, isnta, isntal, isntall``). A bare install reads ``package.json``; ``npm ci``
reads the lockfile. For runners only the package being run is a requirement; the arguments
after it belong to the program. npx stops reading options at the first positional, and an
unknown option before it may swallow the next word as its value (bin/npx-cli.js), so the
package to run cannot be identified: that is refused outright, even with allow-unknown.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from slopguard.adapters.commands.options import (
    Occurrence,
    OptionKind,
    OptionTable,
    ParsedArgs,
    Role,
    find_verb,
    option_issues,
    parse_options,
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
RUNNERS = {"npx": npm.NPX, "pnpx": pnpm.PNPM_DLX}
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


@dataclass(frozen=True, slots=True)
class _Command:
    tool: str  # npm, yarn or pnpm: names the implicit files
    kind: str  # install, ci or run
    parsed: ParsedArgs


def _is_global(parsed: ParsedArgs) -> bool:
    found = [o for o in parsed.occurrences if o.spec.role is Role.GLOBAL]
    return any(o.value is None or o.value == "global" for o in found)


def _family_command(program: str, rest: list[str]) -> _Command | None:
    family = FAMILIES[program]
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
    return _Command(program, kind, parse_options([*rest[:index], *rest[index + 1 :]], table))


def _command(argv: Sequence[str]) -> _Command | None:
    if not argv or (program := program_name(argv[0])) not in TOOLS:
        return None
    if program in RUNNERS:
        tool = "pnpm" if program == "pnpx" else "npm"
        return _Command(tool, "run", _runner_args(program, list(argv[1:])))
    return _family_command(program, list(argv[1:]))


def _runner_args(program: str, rest: list[str]) -> ParsedArgs:
    """Read npx/pnpx options; unknown ones make the package to run ambiguous (refused)."""
    parsed = parse_options(rest, RUNNERS[program])
    issues = tuple(
        ParseIssue(i.location, UNIDENTIFIED_RUNNER, IssueKind.FORBIDDEN_OPTION)
        if i.kind is IssueKind.UNKNOWN_OPTION
        else i
        for i in parsed.issues
    )
    return ParsedArgs(
        parsed.positionals, parsed.occurrences, parsed.after_terminator, parsed.rest, issues
    )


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
        issues += [*bad, *option_issues(command.parsed, _describer(command.parsed))]
        return InstallRequest(
            program_name(argv[0]),
            self._npm.id,
            requirements,
            (),
            tuple(issues),
            optional_manifests=_implicit(command),
        )

    def _parse_specs(
        self, specs: Sequence[str]
    ) -> tuple[tuple[Requirement, ...], list[ParseIssue]]:
        parsed = [parse_npm_spec(s, Source.INSTALL_COMMAND, self._npm, self._pypi) for s in specs]
        issues = [p for p in parsed if isinstance(p, ParseIssue)]
        return tuple(p for p in parsed if not isinstance(p, ParseIssue)), issues
