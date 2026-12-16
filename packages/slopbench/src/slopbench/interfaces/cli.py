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
    return parser


def _plan(config_path: Path) -> int:
    from slopbench.adapters.config.campaign_config import load_campaign_config  # noqa: PLC0415
    from slopbench.adapters.tasks.yaml_bank import YamlTaskRepository  # noqa: PLC0415
    from slopbench.bootstrap.campaign import model_ref, plan_for  # noqa: PLC0415

    config = load_campaign_config(config_path)
    tasks = list(YamlTaskRepository(config.tasks_path).tasks())[: config.task_limit]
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


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "plan":
        return _plan(args.config)
    return asyncio.run(_campaign(args.config, args.limit))


if __name__ == "__main__":
    raise SystemExit(main())
