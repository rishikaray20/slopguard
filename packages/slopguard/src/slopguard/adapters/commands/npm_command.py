"""npm, npx (``npm exec``/``npm x``), yarn and pnpm install-style commands.

Install verbs come from the verified npm alias list (``add, i, in, ins, inst, insta, instal,
install, isnt, isnta, isntal, isntall``). A bare install reads ``package.json``; ``npm ci``
reads the lockfile. For npx-style runners only the package being run is a requirement; the
arguments after it belong to the program.
"""

from collections.abc import Sequence

from slopguard.adapters.parsing.argv import SplitArgs, program_name, split_args
from slopguard.adapters.parsing.npm_spec import parse_npm_spec
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.package import Source
from slopguard.ports.parsing import InstallRequest, ParseIssue

INSTALL_VERBS = frozenset(
    {"add", "i", "in", "ins", "inst", "insta", "instal", "install", "isnt", "isnta", "isntal",
     "isntall"}
)  # fmt: skip
RUNNER_VERBS = frozenset({"exec", "x", "dlx"})
VALUE_OPTIONS = frozenset(
    {
        "--registry", "--prefix", "-w", "--workspace", "--tag", "--omit", "--include", "--cache",
        "--userconfig", "--save-prefix", "--install-strategy", "--loglevel", "-C", "--dir",
        "--filter", "-F", "--cwd", "-p", "--package", "-c", "--call", "--network-timeout",
    }
)  # fmt: skip
MANIFEST = ("package.json",)
LOCKFILE = ("package-lock.json",)
TOOLS = frozenset({"npm", "npx", "yarn", "pnpm", "pnpx"})


def _verb_and_args(program: str, rest: Sequence[str]) -> tuple[str, Sequence[str]] | None:
    if program in {"npx", "pnpx"}:
        return "run", rest
    if not rest:
        return ("install", rest) if program in {"yarn", "pnpm"} else None
    verb, args = rest[0], rest[1:]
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
        split = split_args(args, VALUE_OPTIONS)
        if verb == "ci":
            return InstallRequest(program, self._npm.id, (), LOCKFILE)
        specs = _runner_specs(split) if verb == "run" else split.positionals
        if verb == "install" and not specs:
            return InstallRequest(program, self._npm.id, (), MANIFEST)
        return self._explicit(program, specs, split)

    def _explicit(self, program: str, specs: Sequence[str], split: SplitArgs) -> InstallRequest:
        parsed = [parse_npm_spec(s, Source.INSTALL_COMMAND, self._npm, self._pypi) for s in specs]
        issues = [p for p in parsed if isinstance(p, ParseIssue)]
        if split.has("--registry"):
            issues.append(ParseIssue("argv", "custom registry: names may not come from npmjs.org"))
        requirements = tuple(p for p in parsed if not isinstance(p, ParseIssue))
        return InstallRequest(program, self._npm.id, requirements, (), tuple(issues))
