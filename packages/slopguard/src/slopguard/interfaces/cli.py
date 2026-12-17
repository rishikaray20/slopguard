"""``slopguard`` command line. Only argparse is imported at start-up (cold start < 300 ms).

Exit codes: 0 allow, 1 block, 2 warn (only with ``--strict``), 3 error (bad arguments, unreadable
input, invalid policy or an internal failure). The install wrappers run the real installer only
when the check exits 0.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Coroutine, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn

if TYPE_CHECKING:
    from collections.abc import Mapping

    from slopguard.application.check import Collected, Resolved
    from slopguard.application.install import ResolvedInstall
    from slopguard.bootstrap.cli import CliOptions
    from slopguard.domain.names import PackageName
    from slopguard.domain.package import Requirement
    from slopguard.ports.parsing import InstallRequest, ParseIssue
    from slopguard.ports.report import CheckReport, Location

KNOWN_MANIFESTS = (
    "requirements.txt", "requirements-dev.txt", "pyproject.toml", "uv.lock", "poetry.lock",
    "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock",
)  # fmt: skip
WRAPPED = ("pip", "pip3", "uv", "npm", "npx", "yarn", "pnpm")
BLOCK, ERROR = 1, 3  # ExitCode values, without importing the report module at start-up
ALLOW_UNKNOWN = "--slopguard-allow-unknown"
PARSE_ONLY = "--parse-only"


def _version() -> str:
    from slopguard import __version__  # noqa: PLC0415 - importlib.metadata costs about 70 ms

    return __version__


def _run[T](coroutine: Coroutine[object, object, T]) -> T:
    import asyncio  # noqa: PLC0415 - about 150 ms on Windows; keeps --help and --version fast

    return asyncio.run(coroutine)


class _VersionAction(argparse.Action):
    def __call__(self, parser: argparse.ArgumentParser, *_: object, **__: object) -> None:
        sys.stdout.write(f"slopguard {_version()}\n")
        parser.exit()


class _Parser(argparse.ArgumentParser):
    """Usage errors exit 3 (documented), not argparse's 2, which means "warn" here."""

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(ERROR, f"{self.prog}: error: {message}\n")


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="slopguard",
        description="Check dependencies for hallucinated, squatted or malicious packages.",
        epilog="Exit codes: 0 allow, 1 block, 2 warn (with --strict), 3 error.",
    )
    parser.add_argument("--version", action=_VersionAction, nargs=0, help="show the version")
    parser.add_argument("--policy", type=Path, help="policy YAML (default: the packaged policy)")
    parser.add_argument(
        "--offline", action="store_true", help="use cached data only; never touch the network"
    )
    parser.add_argument("--strict", action="store_true", help="exit 2 when anything warns")
    _add_wrapper_options(parser)
    commands = parser.add_subparsers(dest="command", required=True)
    _add_check(commands.add_parser("check", help="check manifest and lock files"))
    for tool in WRAPPED:
        wrapper = commands.add_parser(tool, help=f"check, then run {tool} if nothing is blocked")
        wrapper.add_argument("args", nargs=argparse.REMAINDER)
    commands.add_parser("refresh-popularity", help="download popularity lists (network)")
    commands.add_parser(
        "refresh-snapshot", help="store the PyPI and partial npm name lists (network)"
    )
    export = commands.add_parser("export-snapshot", help="write the stored name list to a file")
    export.add_argument("--ecosystem", choices=("pypi", "npm"), default="pypi")
    export.add_argument("--dest", type=Path, default=Path("snapshots"))
    return parser


def _add_wrapper_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        ALLOW_UNKNOWN,
        dest="allow_unknown",
        action="store_true",
        help="install wrappers: accept options slopguard does not know (logged)",
    )
    parser.add_argument(
        PARSE_ONLY,
        dest="parse_only",
        action="store_true",
        help="install wrappers: check the named packages only, without asking the package "
        "manager to resolve their dependencies",
    )


def _add_check(check: argparse.ArgumentParser) -> None:
    check.add_argument("files", nargs="*", help="files to check (default: known manifests here)")
    check.add_argument("--format", choices=("text", "json", "sarif"), default="text")
    check.add_argument("--output", type=Path, help="write the report here instead of stdout")
    check.add_argument("--diff", metavar="REV", help="only check dependencies added since git REV")
    check.add_argument("--verbose", action="store_true", help="also list allowed packages")


def _default_files() -> list[str]:
    return [name for name in KNOWN_MANIFESTS if Path(name).is_file()]


def _read(paths: Sequence[str]) -> dict[str, str]:
    return {path: Path(path).read_text(encoding="utf-8") for path in paths}


def _options(args: argparse.Namespace, revision: str = "HEAD") -> "CliOptions":
    from slopguard.bootstrap.cli import CliOptions  # noqa: PLC0415

    return CliOptions(args.policy, args.offline, revision)


async def _assess(
    args: argparse.Namespace,
    files: Sequence[str],
    requirements: "Mapping[Requirement, Sequence[Location]]",
    issues: "Sequence[ParseIssue]",
    baseline: "frozenset[PackageName] | None" = None,
    resolved: "Resolved | None" = None,
) -> "CheckReport":
    from slopguard.bootstrap.cli import open_check_service  # noqa: PLC0415

    async with open_check_service(_options(args), files, Path.cwd()) as service:
        return await service.check(requirements, issues, baseline, tuple(files), resolved)


def _check(args: argparse.Namespace) -> int:
    from slopguard.adapters.vcs.git import names_at, revision_exists  # noqa: PLC0415
    from slopguard.application.check import collect  # noqa: PLC0415
    from slopguard.bootstrap.cli import parsers  # noqa: PLC0415

    files = list(args.files) or _default_files()
    if not files:
        sys.stderr.write("slopguard: no manifest or lock file found; pass file names\n")
        return ERROR
    if args.diff and not revision_exists(Path.cwd(), args.diff):
        sys.stderr.write("slopguard: --diff needs an existing git revision such as origin/main\n")
        return ERROR
    manifests = parsers().manifests
    collected = collect(_read(files), manifests)
    baseline = names_at(Path.cwd(), args.diff, files, manifests) if args.diff else None
    report = _run(_assess(args, files, collected.by_requirement, collected.issues, baseline))
    _emit(report, args)
    return int(report.exit_code(strict=args.strict))


def _emit(report: "CheckReport", args: argparse.Namespace) -> None:
    from slopguard.adapters.output.json_report import render_json  # noqa: PLC0415
    from slopguard.adapters.output.sarif import render_sarif  # noqa: PLC0415
    from slopguard.adapters.output.text import render_text  # noqa: PLC0415

    if args.format == "json":
        text = render_json(report)
    elif args.format == "sarif":
        text = render_sarif(report, _version())
    else:
        text = render_text(report, verbose=args.verbose)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def _unparsed(argv: Sequence[str]) -> int:
    """Fail closed: hand over only commands known not to fetch packages (ADR 0008)."""
    from slopguard.adapters.commands.passthrough import is_known_safe  # noqa: PLC0415
    from slopguard.domain.text import sanitize_line  # noqa: PLC0415

    if is_known_safe(argv):
        return 0
    shown = sanitize_line(" ".join(argv[:2]), 80)
    sys.stderr.write(
        f"slopguard: '{shown}' may download or install packages in a way slopguard does not "
        "check, so it was not run. Run the tool directly if you are sure.\n"
    )
    return ERROR


def _guard_install(args: argparse.Namespace) -> int:
    """Check an install command; return 0 to proceed or the exit code to stop with."""
    argv = [args.command, *args.args]
    request = _parse_install(argv)
    if request is None:
        return _unparsed(argv)
    refusal = _option_refusal(args, request)
    if refusal is not None:
        return refusal
    named = (*request.manifest_files, *_constraint_files(request))
    if missing := [m for m in named if not _local_file(m)]:
        return _refuse(f"cannot read {missing[0]!r} as a local file")
    report, issues = _check_install(args, request)
    return _decide(args, report, issues)


def _option_refusal(args: argparse.Namespace, request: "InstallRequest") -> int | None:
    """Forbidden options always stop the install; unknown ones unless explicitly allowed."""
    from slopguard.ports.parsing import IssueKind  # noqa: PLC0415

    forbidden = [i for i in request.issues if i.kind is IssueKind.FORBIDDEN_OPTION]
    if forbidden:
        return _refuse(forbidden[0].message)
    unknown = [i for i in request.issues if i.kind is IssueKind.UNKNOWN_OPTION]
    if unknown and not args.allow_unknown:
        return _refuse(f"{unknown[0].message} (pass {ALLOW_UNKNOWN} to accept it)")
    if unknown:
        _log_allowed_unknown(args.command, unknown)
    return None


def _log_allowed_unknown(tool: str, issues: "Sequence[ParseIssue]") -> None:
    """Say on stderr, and append to the audit log, which unknown options were let through."""
    from slopguard.bootstrap.cli import record_allowed_unknown  # noqa: PLC0415
    from slopguard.domain.text import sanitize_line  # noqa: PLC0415

    messages = [sanitize_line(i.message, 120) for i in issues]
    for message in messages:
        sys.stderr.write(f"slopguard: {ALLOW_UNKNOWN}: accepted {message}\n")
    record_allowed_unknown(tool, messages)


def _decide(args: argparse.Namespace, report: "CheckReport", issues: "Sequence[ParseIssue]") -> int:
    """Blocked packages stop the install; unchecked parts stop it too; sources only warn."""
    from slopguard.adapters.output.text import render_text  # noqa: PLC0415
    from slopguard.ports.parsing import IssueKind  # noqa: PLC0415

    code = int(report.exit_code(strict=args.strict))
    unchecked = any(i.kind is IssueKind.UNCHECKED for i in issues)
    sources = any(i.kind is IssueKind.SOURCE for i in issues)
    if code or unchecked:
        reason = "nothing was installed" if code else "part of it could not be checked"
        sys.stderr.write(render_text(report) + f"slopguard: install stopped; {reason}.\n")
        return code or ERROR
    if sources:
        sys.stderr.write(render_text(report) + _SOURCE_WARNING)
        return BLOCK if args.strict else 0
    return 0


_SOURCE_WARNING = (
    "slopguard: warning: a package index or registry other than the public default is in "
    "effect; slopguard's registry data cannot vouch for packages served from it "
    "(blocked with --strict).\n"
)


def _parse_install(argv: Sequence[str]) -> "InstallRequest | None":
    from slopguard.bootstrap.cli import parsers  # noqa: PLC0415

    return next((r for c in parsers().commands if (r := c.parse(argv)) is not None), None)


def _collect_install(request: "InstallRequest") -> "tuple[Collected, list[str]]":
    """Read argv, named files and present optional files; return them and the files read."""
    from slopguard.adapters.commands.project import (  # noqa: PLC0415
        implicit_files,
        local_project_files,
    )
    from slopguard.application import check  # noqa: PLC0415
    from slopguard.bootstrap.cli import constraints_parser, parsers  # noqa: PLC0415
    from slopguard.ports.report import Location  # noqa: PLC0415

    implicit = implicit_files(request.optional_manifests, Path.cwd())
    local = local_project_files(request.requirements, Path.cwd())
    named = [*request.manifest_files, *implicit.paths, *local.paths]
    manifests = list(dict.fromkeys(m for m in named if m not in request.requirement_files))
    collected = check.collect(_read(manifests), parsers().manifests)
    collected.issues += [*implicit.issues, *local.issues]
    # pip reads every -r file as a requirements file, whatever its name (bypass R1-r1-2).
    check.collect_as(_read(request.requirement_files), constraints_parser(), collected)
    for requirement in request.requirements:
        collected.add(requirement, Location("command line"))
    return collected, [*request.requirement_files, *manifests]


def _check_install(
    args: argparse.Namespace, request: "InstallRequest"
) -> "tuple[CheckReport, list[ParseIssue]]":
    """Assess what the install would fetch: argv, named files and present optional files."""
    from slopguard.adapters.commands.index_config import index_overrides  # noqa: PLC0415
    from slopguard.application import check  # noqa: PLC0415
    from slopguard.ports.parsing import IssueKind  # noqa: PLC0415

    collected, files = _collect_install(request)
    issues = [
        *(i for i in request.issues if i.kind is not IssueKind.UNKNOWN_OPTION),
        *collected.issues,
        *_constraint_issues(_constraint_files(request)),
        *index_overrides(request.tool),
    ]
    resolved = _resolve(args, request, collected, issues)
    issues += resolved.issues
    found = check.Resolved(resolved.transitive, resolved.unresolved)
    return _run(_assess(args, files, resolved.requirements, issues, None, found)), issues


def _resolve(
    args: argparse.Namespace,
    request: "InstallRequest",
    collected: "Collected",
    issues: "Sequence[ParseIssue]",
) -> "ResolvedInstall":
    """Ask the package manager what it would install (resolver mode), unless that is moot."""
    from slopguard.application.install import ResolvedInstall, skipped, strict  # noqa: PLC0415
    from slopguard.bootstrap.resolving import install_resolution  # noqa: PLC0415
    from slopguard.domain.text import sanitize_line  # noqa: PLC0415
    from slopguard.ports.parsing import IssueKind  # noqa: PLC0415

    requirements = collected.by_requirement
    if args.parse_only or any(i.kind is IssueKind.UNCHECKED for i in issues):
        return ResolvedInstall(requirements)  # asked for, or the install stops anyway
    if args.offline:
        resolved = skipped(requirements, "--offline")
    else:
        resolution = install_resolution(Path.cwd())
        resolved = resolution.resolve(request, requirements, issues, collected.wanted)
        resolved = strict(resolved, issues) if args.strict else resolved
    if resolved.notice:
        sys.stderr.write(
            f"slopguard: resolver mode skipped ({sanitize_line(resolved.notice, 160)}); "
            "only the named packages were checked.\n"
        )
    return resolved


def _constraint_files(request: "InstallRequest") -> "tuple[str, ...]":
    """``-c`` and ``--build-constraint`` files: read alike (bypass R1-r1-6)."""
    return (*request.constraint_files, *request.build_constraint_files)


_DIRECT_CONSTRAINT = "a direct reference in a constraints file: the tool may download it"


def _constraint_issues(paths: "Sequence[str]") -> "list[ParseIssue]":
    """Constraint files add no names, but may carry options (an index) or URLs pip would use."""
    from slopguard.bootstrap.cli import constraints_parser  # noqa: PLC0415
    from slopguard.domain.package import DirectReference  # noqa: PLC0415
    from slopguard.ports.parsing import ParseIssue  # noqa: PLC0415

    parser = constraints_parser()
    issues: list[ParseIssue] = []
    for path, text in _read(paths).items():
        parsed = parser.parse(path, text)
        issues += parsed.issues
        direct = [r for r in parsed.requirements if isinstance(r, DirectReference)]
        issues += [ParseIssue(path, _DIRECT_CONSTRAINT)] if direct else []
    return issues


def _local_file(path: str) -> bool:
    """Tell whether ``path`` is an existing regular file; a URL never is."""
    return "://" not in path and Path(path).is_file()


def _refuse(reason: str) -> int:
    from slopguard.domain.text import sanitize_line  # noqa: PLC0415

    sys.stderr.write(f"slopguard: {sanitize_line(reason, 200)}, so the install was not run.\n")
    return ERROR


def run_real_installer(argv: Sequence[str]) -> int:
    """Hand over to the real installer: exec on POSIX, else a child process (never cmd.exe)."""
    from slopguard.adapters.commands.handover import handover  # noqa: PLC0415

    plan = handover(argv, shutil.which, windows=os.name == "nt")
    if plan.refusal:
        return _refuse(plan.refusal)
    if os.name == "posix":  # pragma: no cover - replaces the process
        os.execv(plan.argv[0], plan.argv)  # noqa: S606 - the user's own install command
    return subprocess.run(plan.argv, check=False).returncode  # noqa: S603


def _refresh(command: str) -> int:
    from slopguard.bootstrap.cli import refresh_popularity, refresh_snapshot  # noqa: PLC0415

    action = refresh_popularity if command == "refresh-popularity" else refresh_snapshot
    sys.stdout.write(json.dumps(_run(action())) + "\n")
    return 0


def _export_snapshot(args: argparse.Namespace) -> int:
    from slopguard.bootstrap.cli import export_snapshot  # noqa: PLC0415
    from slopguard.ports.registry import SourceUnavailableError  # noqa: PLC0415

    try:
        written = export_snapshot(args.ecosystem, args.dest)
    except SourceUnavailableError as exc:  # nothing stored yet: run refresh-snapshot first
        sys.stderr.write(f"slopguard: {exc}\n")
        return ERROR
    sys.stdout.write(json.dumps({"file": str(written)}) + "\n")
    return 0


def _dispatch(args: argparse.Namespace) -> int:
    if args.command == "check":
        return _check(args)
    if args.command in WRAPPED:
        return _guard_install(args) or run_real_installer([args.command, *args.args])
    if args.command == "export-snapshot":
        return _export_snapshot(args)
    return _refresh(args.command)


def _split_wrapped(argv: Sequence[str]) -> tuple[list[str], list[str]] | None:
    """Split ``[global options] TOOL ARGS...`` so argparse never interprets the tool's ARGS.

    argparse's REMAINDER cannot capture arguments that start with an option
    (``slopguard pip --version``), so the wrapped tool's argv is cut off before parsing.
    """
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in WRAPPED:
            return list(argv[: i + 1]), list(argv[i + 1 :])
        if arg == "--policy":
            i += 2
        elif arg.startswith("--policy=") or arg in {
            "--offline",
            "--strict",
            ALLOW_UNKNOWN,
            PARSE_ONLY,
        }:
            i += 1
        else:
            return None
    return None


def _without_allow_flag(head: list[str], tail: list[str]) -> tuple[list[str], list[str]]:
    """Accept ``--slopguard-allow-unknown`` among the tool's options too (never passed on)."""
    end = tail.index("--") if "--" in tail else len(tail)
    if ALLOW_UNKNOWN in tail[:end]:
        tail = [t for t in tail[:end] if t != ALLOW_UNKNOWN] + tail[end:]
        head = [ALLOW_UNKNOWN, *head]
    return head, tail


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    tokens = list(sys.argv[1:] if argv is None else argv)
    split = _split_wrapped(tokens)
    if split is None:
        return _parser().parse_args(tokens)
    head, tail = _without_allow_flag(*split)
    args = _parser().parse_args(head)
    args.args = tail
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse(argv)
    try:
        return _dispatch(args)
    except (OSError, ValueError) as exc:  # includes UnicodeDecodeError and policy errors
        sys.stderr.write(f"slopguard: {type(exc).__name__}: {exc}\n")
        return ERROR
    except Exception as exc:  # noqa: BLE001 - last-resort boundary: report, exit 3
        sys.stderr.write(f"slopguard: internal error: {type(exc).__name__}: {exc}\n")
        return ERROR


if __name__ == "__main__":
    raise SystemExit(main())
