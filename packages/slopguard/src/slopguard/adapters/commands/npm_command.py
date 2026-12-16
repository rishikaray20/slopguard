"""npm, npx (``npm exec``/``npm x``), yarn and pnpm install-style commands.

Install verbs come from the verified npm alias list (``add, i, in, ins, inst, insta, instal,
install, isnt, isnta, isntal, isntall``). A bare install reads ``package.json``; ``npm ci``
reads the lockfile. For npx-style runners only the package being run is a requirement; the
arguments after it belong to the program.
"""

from collections.abc import Sequence

from slopguard.adapters.parsing.argv import SplitArgs, program_name, split_args, verb_index
from slopguard.adapters.parsing.npm_spec import parse_npm_spec
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.package import Requirement, Source
from slopguard.ports.parsing import InstallRequest, ParseIssue

INSTALL_VERBS = frozenset(
    {"add", "i", "in", "ins", "inst", "insta", "instal", "install", "isnt", "isnta", "isntal",
     "isntall"}
)  # fmt: skip
RUNNER_VERBS = frozenset({"exec", "x", "dlx"})
# Long options that take a value in npm, yarn and pnpm alike.
_LONG_VALUE = frozenset(
    {
        "--registry", "--reg", "--prefix", "--workspace", "--tag", "--omit", "--include",
        "--cache", "--userconfig", "--save-prefix", "--install-strategy", "--loglevel", "--dir",
        "--filter", "--cwd", "--package", "--call", "--network-timeout",
    }
)  # fmt: skip
# Short flags differ per tool (pnpm -w is --workspace-root, npm -p is --parseable outside
# exec, yarn berry -C is --caret). A flag missing here is read as boolean, so the token after
# it is checked as a package: the safe direction.
_SHORT_VALUE = {
    "npm": frozenset({"-w", "-C"}),
    "npx": frozenset({"-p", "-c", "-w", "-C"}),
    "pnpm": frozenset({"-C", "-F"}),
    "pnpx": frozenset({"-C", "-F"}),  # pnpx is pnpm dlx: -c is the boolean --shell-mode
    "yarn": frozenset(),
}
# The package option of the runners: ``npm exec``/``npx`` ``-p``/``-c`` and yarn ``dlx -p`` take
# a value; in ``pnpm dlx``/``pnpx`` ``-c`` is the boolean ``--shell-mode``.
_RUNNER_SHORT = {
    "npm": frozenset({"-p", "-c"}),
    "npx": frozenset({"-p", "-c"}),
    "yarn": frozenset({"-p"}),
    "pnpm": frozenset(),
    "pnpx": frozenset(),
}
# Options a runner may carry before the package. npm reads every option before the first
# positional, and many npm configs take a value, which would make the value look like the
# package; so any other option there is refused rather than guessed.
_RUNNER_KNOWN = frozenset(
    {
        "--package", "--call", "--yes", "--no", "--quiet", "--silent", "--workspace",
        "--workspaces", "--include-workspace-root", "--shell-mode", "--prefer-offline",
        "-p", "-c", "-y", "-q", "-s", "-w", "-C",
    }
)  # fmt: skip
# ``npm ci`` installs the lockfile; npm-shrinkwrap.json takes precedence over package-lock.json.
CI_FILES = ("package.json", "npm-shrinkwrap.json", "package-lock.json")
# Options that make the tool work on a project somewhere else; its files are not read here.
# (``-C`` is npm's --prefix and pnpm's --dir, but yarn berry's boolean --caret.)
PROJECT_DIR = ("--prefix", "--dir", "--cwd")
PROJECT_DIR_SHORT = frozenset({"npm", "npx", "pnpm", "pnpx"})
PROJECT_DIR_ISSUE = "the install targets another project directory, which is not read"
# Read when present by an install in a project (package.json plus the tool's lockfile): a bare
# install, and also ``npm install x``, which installs everything else the project lists too.
IMPLICIT = {
    "npm": ("package.json", "npm-shrinkwrap.json", "package-lock.json"),
    "yarn": ("package.json", "yarn.lock"),
    "pnpm": ("package.json", "pnpm-lock.yaml"),
}
TOOLS = frozenset({"npm", "npx", "yarn", "pnpm", "pnpx"})
REGISTRY_ISSUE = "custom registry or config: names may not come from npmjs.org"
UNKNOWN_RUNNER_OPTION = "option before the package to run is not understood"


def value_options(program: str, verb: str) -> frozenset[str]:
    short = _SHORT_VALUE.get(program, frozenset())
    runner = _RUNNER_SHORT.get(program, frozenset()) if verb == "run" else frozenset()
    return _LONG_VALUE | short | runner


def overrides_config(flag: str) -> bool:
    """Tell whether an npm/yarn/pnpm option points the install at another registry or config.

    Any ``...registry`` key (``--registry``, ``--@scope:registry``), npm's abbreviations of
    ``--registry`` (``--reg``, ``--regis``) and the user/global config file options.
    """
    # npm's option parser also takes long options with one dash: -registry=URL, -reg URL
    name = flag.split("=", 1)[0].lstrip("-").lower()
    if not flag.startswith("-") or len(name) < 2:  # noqa: PLR2004 - short flags are -x
        return False
    abbreviates = any(
        len(name) >= minimum and full.startswith(name)
        for full, minimum in (("registry", 3), ("userconfig", 5), ("globalconfig", 7))
    )
    return abbreviates or name.endswith("registry")


def _is_global(split: SplitArgs) -> bool:
    return split.has("-g", "--global") or "global" in split.values("--location")


def _verb_and_args(program: str, rest: Sequence[str]) -> tuple[str, list[str]] | None:
    """Find the verb after any leading global options; return (verb kind, the other args)."""
    if program in {"npx", "pnpx"}:
        return "run", list(rest)
    index = verb_index(rest, value_options(program, "install"))
    if index is None:
        bare = not rest and program in {"yarn", "pnpm"}
        return ("install", []) if bare else None
    verb, args = rest[index], [*rest[:index], *rest[index + 1 :]]
    if verb in INSTALL_VERBS:
        return "install", args
    if verb in RUNNER_VERBS:
        return "run", args
    if verb == "ci" and program == "npm":
        return "ci", args
    return None


def _runner_specs(split: SplitArgs) -> tuple[str, ...]:
    explicit = split.values("-p", "--package")
    if explicit:
        return explicit
    first = split.positionals[:1] or split.after_terminator[:1]
    return tuple(first)


def _runner_issues(args: Sequence[str], values: frozenset[str]) -> list[ParseIssue]:
    """Refuse options a runner does not document before the package to run."""
    index = 0
    while index < len(args) and args[index] != "--" and args[index].startswith("-"):
        flag = args[index].split("=", 1)[0]
        if flag not in _RUNNER_KNOWN:
            return [ParseIssue("argv", UNKNOWN_RUNNER_OPTION)]
        index += 2 if flag == args[index] and flag in values else 1
    return []


def _project_dir_issues(program: str, split: SplitArgs) -> list[ParseIssue]:
    dir_flags = (*PROJECT_DIR, "-C") if program in PROJECT_DIR_SHORT else PROJECT_DIR
    if not _is_global(split) and split.has(*dir_flags):
        return [ParseIssue("argv", PROJECT_DIR_ISSUE)]
    return []


def _specs(
    verb: str, args: Sequence[str], split: SplitArgs, values: frozenset[str]
) -> tuple[tuple[str, ...], list[ParseIssue]]:
    """Return the package specs a command installs, plus issues about the command itself."""
    if verb != "run":  # npm, yarn and pnpm install names given after "--" as well
        return (*split.positionals, *split.after_terminator), []
    specs = _runner_specs(split)
    issues = _runner_issues(args, values)
    if not specs:
        issues.append(ParseIssue("argv", "no package to run was found"))
    return specs, issues


class NpmCommandParser:
    """Implements InstallCommandParser for the JavaScript installers."""

    def __init__(self, npm: Ecosystem, pypi: Ecosystem) -> None:
        self._npm = npm
        self._pypi = pypi

    def parse(self, argv: Sequence[str]) -> InstallRequest | None:
        if not argv or (program := program_name(argv[0])) not in TOOLS:
            return None
        found = _verb_and_args(program, list(argv[1:]))
        if found is None:
            return None
        verb, args = found
        values = value_options(program, verb)
        split = split_args(args, values)
        if verb == "ci":
            return InstallRequest(
                program, self._npm.id, (), (), self._registry(split), optional_manifests=CI_FILES
            )
        specs, issues = _specs(verb, args, split, values)
        local = verb == "install" and not _is_global(split)
        implicit = IMPLICIT.get(program, IMPLICIT["npm"]) if local else ()
        requirements, bad = self._parse_specs(specs)
        issues += [*self._registry(split), *bad, *_project_dir_issues(program, split)]
        return InstallRequest(
            program, self._npm.id, requirements, (), tuple(issues), optional_manifests=implicit
        )

    def _parse_specs(
        self, specs: Sequence[str]
    ) -> tuple[tuple[Requirement, ...], list[ParseIssue]]:
        parsed = [parse_npm_spec(s, Source.INSTALL_COMMAND, self._npm, self._pypi) for s in specs]
        issues = [p for p in parsed if isinstance(p, ParseIssue)]
        return tuple(p for p in parsed if not isinstance(p, ParseIssue)), issues

    @staticmethod
    def _registry(split: SplitArgs) -> tuple[ParseIssue, ...]:
        if any(overrides_config(flag) for flag, _ in split.options):
            return (ParseIssue("argv", REGISTRY_ISSUE),)
        return ()
