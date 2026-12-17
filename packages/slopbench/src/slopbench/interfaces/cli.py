"""``slopbench`` command line. Heavy modules are imported inside each command (cold start)."""

import argparse
import asyncio
import dataclasses
import json
import sys
from collections.abc import Sequence
from pathlib import Path

PINS = Path("config/dataset-pins.json")  # committed; the trust anchor of dataset-fetch (ADR 0011)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="slopbench", description="Package-hallucination research harness"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="print the run plan size for a campaign config")
    plan.add_argument("--config", type=Path, required=True)
    campaign = commands.add_parser("campaign", help="run (or resume) a measurement campaign")
    campaign.add_argument("--config", type=Path, required=True)
    campaign.add_argument("--limit", type=int, default=None, help="run at most N pending runs")
    _dataset_commands(commands)
    headline = commands.add_parser("headline", help="write the README headline from metrics")
    headline.add_argument("--config", type=Path, required=True)
    headline.add_argument("--readme", type=Path, default=Path("README.md"))
    headline.add_argument("--allow-synthetic", action="store_true")
    for name, text in (
        ("classify", "assign point-in-time verdicts to every mentioned name"),
        ("label", "build the 4-stratum labelled set (written under withheld/)"),
        ("fit-policy", "fit guard weights and thresholds on the dev split"),
        ("evaluate", "compute metrics from raw results into results/<campaign>/metrics.json"),
        ("report", "evaluate, then render report.md and the paper's generated LaTeX"),
        ("pipeline", "campaign, classify, label, fit-policy, evaluate and report in one go"),
        ("disclose", "write disclosure DRAFTS for suspicious names (never sent)"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--config", type=Path, required=True)
    return parser


def _dataset_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    export = commands.add_parser("dataset-export", help="bundle aggregate files for release")
    export.add_argument("--config", type=Path, required=True)
    export.add_argument("--dest", type=Path, default=Path("dataset"))
    pin = commands.add_parser("dataset-pin", help="pin an exported bundle's sizes and sha256")
    pin.add_argument("--bundle", type=Path, required=True, help="directory made by dataset-export")
    pin.add_argument("--base-url", required=True, help="https URL the bundle will be served from")
    pin.add_argument("--name", default=None, help="release name (default: bundle directory name)")
    pin.add_argument("--pins", type=Path, default=PINS)
    fetch = commands.add_parser("dataset-fetch", help="download a pinned aggregate bundle")
    fetch.add_argument("--release", required=True, help="release name in the pins file")
    fetch.add_argument("--dest", type=Path, required=True)
    fetch.add_argument("--pins", type=Path, default=PINS)


def _plan(config_path: Path) -> int:
    from slopbench.adapters.config.campaign_config import load_campaign_config  # noqa: PLC0415
    from slopbench.adapters.tasks.yaml_bank import YamlTaskRepository  # noqa: PLC0415
    from slopbench.application.campaign import sample_tasks  # noqa: PLC0415
    from slopbench.bootstrap.campaign import model_ref, plan_for  # noqa: PLC0415

    config = load_campaign_config(config_path)
    tasks = sample_tasks(YamlTaskRepository(config.tasks_path).tasks(), config.task_limit)
    plan = plan_for(config, [model_ref(m) for m in config.models], tasks)
    sys.stdout.write(
        json.dumps({"campaign": config.name, "runs": sum(1 for _ in plan.run_keys())}) + "\n"
    )
    return 0


async def _campaign(config_path: Path, limit: int | None) -> int:
    from slopbench.adapters.config.campaign_config import load_campaign_config  # noqa: PLC0415
    from slopbench.bootstrap.campaign import open_campaign  # noqa: PLC0415

    config = load_campaign_config(config_path)
    async with open_campaign(config) as campaign:
        summary = await campaign.runner.run(campaign.plan, limit)
    report = {"campaign": config.name, **dataclasses.asdict(summary)}
    sys.stdout.write(json.dumps(report) + "\n")
    return 0


async def _classify(config_path: Path) -> int:
    from slopbench.adapters.config.campaign_config import load_campaign_config  # noqa: PLC0415
    from slopbench.bootstrap.analysis import run_classification  # noqa: PLC0415

    summary = await run_classification(load_campaign_config(config_path))
    verdicts = {
        tag: {v.value: n for v, n in sorted(c.items())} for tag, c in summary.verdicts.items()
    }
    report = {"verdicts": verdicts, "integrity": dataclasses.asdict(summary.integrity)}
    sys.stdout.write(json.dumps(report, sort_keys=True) + "\n")
    return 0


async def _label(config_path: Path) -> int:
    from slopbench.adapters.config.campaign_config import load_campaign_config  # noqa: PLC0415
    from slopbench.bootstrap.analysis import run_labelling  # noqa: PLC0415

    report = await run_labelling(load_campaign_config(config_path))
    sys.stdout.write(json.dumps(dataclasses.asdict(report), sort_keys=True) + "\n")
    return 0


async def _fit_policy(config_path: Path) -> int:
    from slopbench.adapters.config.campaign_config import load_campaign_config  # noqa: PLC0415
    from slopbench.bootstrap.analysis import run_fit_policy  # noqa: PLC0415

    report = await run_fit_policy(load_campaign_config(config_path))
    sys.stdout.write(json.dumps(dataclasses.asdict(report), sort_keys=True) + "\n")
    return 0


async def _evaluate(config_path: Path) -> int:
    from slopbench.adapters.config.campaign_config import load_campaign_config  # noqa: PLC0415
    from slopbench.bootstrap.report import metrics_path, run_evaluation  # noqa: PLC0415

    config = load_campaign_config(config_path)
    doc = await run_evaluation(config)
    summary = {"metrics": str(metrics_path(config)), "synthetic": doc["meta"]["synthetic"]}
    sys.stdout.write(json.dumps(summary) + "\n")
    return 0


async def _report(config_path: Path) -> int:
    from slopbench.adapters.config.campaign_config import load_campaign_config  # noqa: PLC0415
    from slopbench.bootstrap.report import render_report, run_evaluation  # noqa: PLC0415

    config = load_campaign_config(config_path)
    await run_evaluation(config)
    sys.stdout.write(json.dumps(dataclasses.asdict(render_report(config))) + "\n")
    return 0


async def _pipeline(config_path: Path) -> int:
    """Every stage in order. A refused fit (too few dev examples) keeps the priors."""
    from slopguard.domain.errors import DomainError  # noqa: PLC0415

    for stage in (_campaign_all, _classify, _label):
        await stage(config_path)
    try:
        await _fit_policy(config_path)
    except DomainError as exc:
        sys.stdout.write(json.dumps({"fit-policy": f"skipped: {exc}"}) + "\n")
    return await _report(config_path)


async def _disclose(config_path: Path) -> int:
    from slopbench.adapters.config.campaign_config import load_campaign_config  # noqa: PLC0415
    from slopbench.bootstrap.disclosure import run_disclosure  # noqa: PLC0415

    report = await run_disclosure(load_campaign_config(config_path))
    sys.stdout.write(json.dumps(dataclasses.asdict(report), sort_keys=True) + "\n")
    if report.drafts and not report.synthetic:
        sys.stderr.write(
            f"slopbench: {report.drafts} disclosure draft(s) written, {report.new_reports} "
            "not yet covered by an advisory. HARD STOP: a human must review them; "
            "nothing has been sent.\n"
        )
    return 0


async def _campaign_all(config_path: Path) -> int:
    return await _campaign(config_path, None)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _dispatch(args)
    except (ValueError, OSError) as exc:  # DomainError and pydantic errors are ValueErrors
        sys.stderr.write(f"slopbench: {type(exc).__name__}: {exc}\n")
        return 2


def _dataset(args: argparse.Namespace) -> int:
    import os  # noqa: PLC0415

    from slopbench.adapters.config.campaign_config import load_campaign_config  # noqa: PLC0415
    from slopbench.bootstrap.dataset import (  # noqa: PLC0415
        download_dataset,
        export_dataset,
        pin_bundle,
        save_files,
    )

    if args.command == "dataset-export":
        target = export_dataset(load_campaign_config(args.config), args.dest)
        sys.stdout.write(json.dumps({"bundle": str(target)}) + "\n")
        return 0
    if args.command == "dataset-pin":
        name = pin_bundle(args.bundle, args.base_url, args.pins, args.name)
        sys.stdout.write(json.dumps({"pinned": name, "pins": str(args.pins)}) + "\n")
        return 0
    from slopguard.domain.contact import checked_contact  # noqa: PLC0415

    configured = os.environ.get("SLOPGUARD_CONTACT", "").strip()
    if not configured:  # section 2 rule 5: no request without a contact in the User-Agent
        msg = "set SLOPGUARD_CONTACT to an address the host can reach you at"
        raise ValueError(msg)
    contact = checked_contact(configured)
    files = asyncio.run(download_dataset(args.pins, args.release, contact))
    written = save_files(args.dest, files)
    sys.stdout.write(json.dumps({"files": [str(p) for p in written]}) + "\n")
    return 0


def _headline(args: argparse.Namespace) -> int:
    from slopbench.adapters.config.campaign_config import load_campaign_config  # noqa: PLC0415
    from slopbench.bootstrap.report import update_headline  # noqa: PLC0415

    config = load_campaign_config(args.config)
    update_headline(config, args.readme, allow_synthetic=args.allow_synthetic)
    sys.stdout.write(json.dumps({"readme": str(args.readme)}) + "\n")
    return 0


def _dispatch(args: argparse.Namespace) -> int:
    if args.command == "plan":
        return _plan(args.config)
    if args.command.startswith("dataset-"):
        return _dataset(args)
    if args.command == "campaign":
        return asyncio.run(_campaign(args.config, args.limit))
    if args.command == "headline":
        return _headline(args)
    return asyncio.run(COMMANDS[args.command](args.config))


COMMANDS = {
    "classify": _classify,
    "label": _label,
    "fit-policy": _fit_policy,
    "evaluate": _evaluate,
    "report": _report,
    "pipeline": _pipeline,
    "disclose": _disclose,
}

if __name__ == "__main__":
    raise SystemExit(main())
