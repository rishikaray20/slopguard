"""``slopguard`` command line. Only argparse is imported at start-up (cold start < 300 ms).

Exit codes: 0 nothing blocked, 1 blocked (or warned with ``--fail-on warn``), 2 usage or input
error, 3 internal error. The install wrappers run the real installer only when nothing is blocked.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Coroutine, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

    from slopguard.bootstrap.cli import CliOptions
    from slopguard.domain.names import PackageName
    from slopguard.domain.package import Requirement
    from slopguard.domain.risk import Decision
    from slopguard.ports.parsing import ParseIssue
    from slopguard.ports.report import CheckReport, Location

KNOWN_MANIFESTS = (
    "requirements.txt", "requirements-dev.txt", "pyproject.toml", "uv.lock", "poetry.lock",
    "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock",
)  # fmt: skip
WRAPPED = ("pip", "pip3", "uv", "npm", "npx", "yarn", "pnpm")
USAGE, INTERNAL = 2, 3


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


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="slopguard",
        description="Check dependencies for hallucinated, squatted or malicious packages.",
        epilog="Exit codes: 0 ok, 1 blocked, 2 usage or input error, 3 internal error.",
    )
    parser.add_argument("--version", action=_VersionAction, nargs=0, help="show the version")
    parser.add_argument("--policy", type=Path, help="policy YAML (default: the packaged policy)")
    parser.add_argument(
        "--offline", action="store_true", help="use cached data only; never touch the network"
    )
    parser.add_argument("--fail-on", choices=("block", "warn"), default="block")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="check manifest and lock files")
    check.add_argument("files", nargs="*", help="files to check (default: known manifests here)")
    check.add_argument("--format", choices=("text", "json", "sarif"), default="text")
    check.add_argument("--output", type=Path, help="write the report here instead of stdout")
    check.add_argument("--diff", metavar="REV", help="only check dependencies added since git REV")
    check.add_argument("--verbose", action="store_true", help="also list allowed packages")
    for tool in WRAPPED:
        wrapper = commands.add_parser(tool, help=f"check, then run {tool} if nothing is blocked")
        wrapper.add_argument("args", nargs=argparse.REMAINDER)
    commands.add_parser("refresh-popularity", help="download popularity lists (network)")
    commands.add_parser("refresh-snapshot", help="download the PyPI name list (network)")
    return parser


def _default_files() -> list[str]:
    return [name for name in KNOWN_MANIFESTS if Path(name).is_file()]


def _read(paths: Sequence[str]) -> dict[str, str]:
    return {path: Path(path).read_text(encoding="utf-8") for path in paths}


def _options(args: argparse.Namespace, revision: str = "HEAD") -> "CliOptions":
    from slopguard.bootstrap.cli import CliOptions  # noqa: PLC0415

    return CliOptions(args.policy, args.offline, revision)


def _fail_on(args: argparse.Namespace) -> "Decision":
    from slopguard.domain.risk import Decision  # noqa: PLC0415

    return Decision(args.fail_on)


async def _assess(
    args: argparse.Namespace,
    files: Sequence[str],
    requirements: "Mapping[Requirement, Sequence[Location]]",
    issues: "Sequence[ParseIssue]",
    baseline: "frozenset[PackageName] | None" = None,
) -> "CheckReport":
    from slopguard.bootstrap.cli import open_check_service  # noqa: PLC0415

    async with open_check_service(_options(args), files, Path.cwd()) as service:
        return await service.check(requirements, issues, baseline, tuple(files))


def _check(args: argparse.Namespace) -> int:
    from slopguard.adapters.vcs.git import names_at, revision_exists  # noqa: PLC0415
    from slopguard.application.check import collect  # noqa: PLC0415
    from slopguard.bootstrap.cli import parsers  # noqa: PLC0415

    files = list(args.files) or _default_files()
    if not files:
        sys.stderr.write("slopguard: no manifest or lock file found; pass file names\n")
        return USAGE
    if args.diff and not revision_exists(Path.cwd(), args.diff):
        sys.stderr.write("slopguard: --diff needs an existing git revision such as origin/main\n")
        return USAGE
    manifests = parsers().manifests
    collected = collect(_read(files), manifests)
    baseline = names_at(Path.cwd(), args.diff, files, manifests) if args.diff else None
    report = _run(_assess(args, files, collected.by_requirement, collected.issues, baseline))
    _emit(report, args)
    return int(report.exit_code(_fail_on(args)))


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


def _guard_install(args: argparse.Namespace) -> int:
    """Check an install command; return 0 to proceed or the exit code to stop with."""
    from slopguard.adapters.output.text import render_text  # noqa: PLC0415
    from slopguard.application.check import collect  # noqa: PLC0415
    from slopguard.bootstrap.cli import parsers  # noqa: PLC0415
    from slopguard.ports.report import Location  # noqa: PLC0415

    argv = [args.command, *args.args]
    p = parsers()
    request = next((r for c in p.commands if (r := c.parse(argv)) is not None), None)
    if request is None:
        return 0  # not an install: nothing to check
    manifests = [m for m in request.manifest_files if Path(m).is_file()]
    collected = collect(_read(manifests), p.manifests)
    for requirement in request.requirements:
        collected.add(requirement, Location("command line"))
    issues = [*request.issues, *collected.issues]
    report = _run(_assess(args, manifests, collected.by_requirement, issues))
    code = int(report.exit_code(_fail_on(args)))
    if code:
        stop = "slopguard: install stopped; nothing was installed.\n"
        sys.stderr.write(render_text(report) + stop)
    return code


def run_real_installer(argv: Sequence[str]) -> int:
    """Hand over to the real installer (exec on POSIX; a child process elsewhere)."""
    program = shutil.which(argv[0])
    if program is None:
        sys.stderr.write(f"slopguard: {argv[0]} not found on PATH\n")
        return USAGE
    if os.name == "posix":  # pragma: no cover - replaces the process
        os.execv(program, [program, *argv[1:]])  # noqa: S606 - the user's own install command
    return subprocess.run([program, *argv[1:]], check=False).returncode  # noqa: S603


def _refresh(command: str) -> int:
    from slopguard.bootstrap.cli import refresh_popularity, refresh_snapshot  # noqa: PLC0415

    action = refresh_popularity if command == "refresh-popularity" else refresh_snapshot
    sys.stdout.write(json.dumps(_run(action())) + "\n")
    return 0


def _dispatch(args: argparse.Namespace) -> int:
    if args.command == "check":
        return _check(args)
    if args.command in WRAPPED:
        return _guard_install(args) or run_real_installer([args.command, *args.args])
    return _refresh(args.command)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _dispatch(args)
    except (OSError, ValueError) as exc:  # includes UnicodeDecodeError and policy errors
        sys.stderr.write(f"slopguard: {type(exc).__name__}: {exc}\n")
        return USAGE
    except Exception as exc:  # noqa: BLE001 - last-resort boundary: report, exit 3
        sys.stderr.write(f"slopguard: internal error: {type(exc).__name__}: {exc}\n")
        return INTERNAL


if __name__ == "__main__":
    raise SystemExit(main())
