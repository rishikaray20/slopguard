"""``slopbench`` command line. Heavy modules are imported inside each command (cold start)."""

import argparse
import asyncio
import dataclasses
import json
import sys
from collections.abc import Sequence
from pathlib import Path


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
    for name, text in (
        ("classify", "assign point-in-time verdicts to every mentioned name"),
        ("label", "build the 4-stratum labelled set (written under withheld/)"),
        ("fit-policy", "fit guard weights and thresholds on the dev split"),
        ("evaluate", "compute metrics from raw results into results/<campaign>/metrics.json"),
        ("report", "evaluate, then render report.md and the paper's generated LaTeX"),
        ("pipeline", "campaign, classify, label, fit-policy, evaluate and report in one go"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--config", type=Path, required=True)
    return parser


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
    report = {tag: {v.value: n for v, n in sorted(c.items())} for tag, c in summary.items()}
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


async def _campaign_all(config_path: Path) -> int:
    return await _campaign(config_path, None)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _dispatch(args)
    except (ValueError, OSError) as exc:  # DomainError and pydantic errors are ValueErrors
        sys.stderr.write(f"slopbench: {type(exc).__name__}: {exc}\n")
        return 2


def _dispatch(args: argparse.Namespace) -> int:
    if args.command == "plan":
        return _plan(args.config)
    if args.command == "classify":
        return asyncio.run(_classify(args.config))
    if args.command == "label":
        return asyncio.run(_label(args.config))
    if args.command == "fit-policy":
        return asyncio.run(_fit_policy(args.config))
    if args.command in COMMANDS:
        return asyncio.run(COMMANDS[args.command](args.config))
    return asyncio.run(_campaign(args.config, args.limit))


COMMANDS = {"evaluate": _evaluate, "report": _report, "pipeline": _pipeline}

if __name__ == "__main__":
    raise SystemExit(main())
