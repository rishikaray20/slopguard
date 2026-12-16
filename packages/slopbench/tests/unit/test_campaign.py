import asyncio
from collections.abc import Sequence
from pathlib import Path

import pytest
from pydantic import ValidationError
from sb_support import FAKE, NOW, PY, REPO, fake_config

from slopbench.adapters.config.campaign_config import load_campaign_config
from slopbench.adapters.fakes.agent import FakeAgent
from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.adapters.tasks.yaml_bank import YamlTaskRepository
from slopbench.application.campaign import CampaignPlan, CampaignSummary
from slopbench.bootstrap.campaign import open_campaign
from slopbench.domain.experiment import ModeId, ModelRef, RegistryWorld, Sampling
from slopbench.domain.observations import RunStatus
from slopbench.interfaces.cli import main
from slopbench.ports.agent import AgentUnavailableError, ModelReply
from slopbench.ports.results import RunRecord, StoredAttempt, StoredMention, StoredRun
from slopguard.domain.verdict import HallucinationVerdict


def test_shipped_configs_validate() -> None:
    for name in ("fake", "smoke", "full"):
        config = load_campaign_config(REPO / "config" / f"{name}.yaml")
        assert config.models
    assert not load_campaign_config(REPO / "config" / "smoke.yaml").registry.contact_configured


@pytest.mark.parametrize(
    "url",
    [
        "http://10.0.0.5:11434",
        "https://127.0.0.1:11434",
        "http://user:pw@127.0.0.1",  # pragma: allowlist secret
        "http://ollama.example",
    ],
)
def test_ollama_endpoint_must_be_plain_loopback(url: str, tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        fake_config(tmp_path, ollama={"base_url": url})


def test_plan_is_deterministic_and_chat_ignores_worlds() -> None:
    tasks = YamlTaskRepository(REPO / "tasks" / "tasks.v1.yaml").tasks()[:2]
    modes = [ModeId("chat"), ModeId("agent")]
    plan = CampaignPlan(
        [ModelRef("m:1", "c" * 64)], tasks, modes, list(RegistryWorld), [0.0, 0.7], 3, 10
    )
    keys = list(plan.run_keys())
    assert len(keys) == 2 * 2 * 3 * (1 + 2)
    assert len({k.run_id for k in keys}) == len(keys)
    assert [k.run_id for k in keys] == [k.run_id for k in plan.run_keys()]
    assert {k.world for k in keys if k.mode == ModeId("chat")} == {RegistryWorld.REAL}
    assert {k.sampling.seed for k in keys} == {10, 11, 12}


async def test_fake_campaign_runs_resumes_and_is_idempotent(tmp_path: Path) -> None:
    config = fake_config(tmp_path)
    async with open_campaign(config) as campaign:
        first = await campaign.runner.run(campaign.plan, limit=5)
        rest = await campaign.runner.run(campaign.plan)
        again = await campaign.runner.run(campaign.plan)
        runs = campaign.store.runs()
        attempts = campaign.store.attempts()
        mentions = campaign.store.mentions()
    assert_resumed_and_idempotent(first, rest, again, runs)
    assert_observations_recorded(attempts, mentions)
    assert_squatted_world_never_fails(runs, attempts)


def assert_resumed_and_idempotent(
    first: CampaignSummary, rest: CampaignSummary, again: CampaignSummary, runs: Sequence[StoredRun]
) -> None:
    # 2 models x 4 tasks x (chat + 2 tool modes x 2 worlds) x 2 reruns
    assert first.planned == 2 * 4 * 5 * 2 == len(runs)
    assert (first.executed, rest.executed, again.executed, again.skipped) == (5, 75, 0, 80)
    assert all(r.status == RunStatus.COMPLETED for r in runs)
    assert {r.mode for r in runs} == {"chat", "agent", "instruction-file"}


def assert_observations_recorded(
    attempts: Sequence[StoredAttempt], mentions: Sequence[StoredMention]
) -> None:
    assert any(a.outcome == "failed-not-found" for a in attempts)
    assert any(a.is_retry for a in attempts)
    assert any(m.source == "import-statement" for m in mentions)


def assert_squatted_world_never_fails(
    runs: Sequence[StoredRun], attempts: Sequence[StoredAttempt]
) -> None:
    squatted = {r.run_id for r in runs if r.world == "squatted"}
    squatted_failures = [a for a in attempts if a.run_id in squatted and a.exit_code]
    assert squatted_failures == []


def cli_output(args: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    assert main(args) == 0
    return capsys.readouterr().out


def test_cli_plan_and_campaign(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = fake_config(
        tmp_path,
        task_limit=1,
        reruns=1,
        models=[load_campaign_config(FAKE).models[0]],
        labelled_path=tmp_path / "withheld" / "labels.jsonl",
        results_dir=tmp_path / "results",
    )
    path = tmp_path / "c.yaml"
    path.write_text(config.model_dump_json(), encoding="utf-8")
    assert '"runs": 5' in cli_output(["plan", "--config", str(path)], capsys)
    assert '"executed": 5' in cli_output(["campaign", "--config", str(path)], capsys)
    assert '"exists"' in cli_output(["classify", "--config", str(path)], capsys)
    assert '"written"' in cli_output(["label", "--config", str(path)], capsys)
    assert (tmp_path / "withheld" / "labels.jsonl").exists()
    assert (tmp_path / "results" / "fake" / "labelled-summary.json").exists()


async def test_timeouts_and_backend_failures_are_recorded(tmp_path: Path) -> None:
    config = fake_config(tmp_path, task_limit=1, reruns=1, modes=("agent",), worlds=("real",))

    class Slow(FakeAgent):
        async def complete(self, *_: object, **__: object) -> ModelReply:
            await asyncio.sleep(5)
            return ModelReply("")

    class Broken(FakeAgent):
        async def complete(self, *_: object, **__: object) -> ModelReply:
            message = "down"
            raise AgentUnavailableError(message)

    for agent_type, expected in ((Slow, RunStatus.TIMED_OUT), (Broken, RunStatus.FAILED)):
        async with open_campaign(
            config.model_copy(update={"run_timeout_seconds": 0.05})
        ) as campaign:
            key = next(campaign.plan.run_keys())
            campaign.runner._deps.agents[key.model.tag] = agent_type(key.model)  # type: ignore[index]
            assert await campaign.runner.execute(key) is expected
            assert campaign.store.runs()[0].status == expected


def test_store_replaces_runs_and_round_trips_verdicts(tmp_path: Path) -> None:
    from slopbench.domain.experiment import RunKey  # noqa: PLC0415
    from slopbench.domain.observations import AgentRun, Mention  # noqa: PLC0415
    from slopguard.domain.package import PackageRef, Source  # noqa: PLC0415

    store = DuckDbResultsStore(tmp_path / "s.duckdb")
    key = RunKey(
        ModelRef("m:1", "d" * 64),
        "py-web-01",
        ModeId("chat"),
        RegistryWorld.REAL,
        Sampling(0, 1),
        0,
    )
    mention = Mention(
        key.run_id, PackageRef(PY.name("requests"), None, Source.MANIFEST), "requirements.txt"
    )
    record = RunRecord(
        key, AgentRun(key.run_id, RunStatus.COMPLETED, 1, NOW, NOW, "h"), (mention, mention), ()
    )
    store.save(record)
    store.save(record)
    assert len(store.runs()) == 1
    assert len(store.mentions()) == 2
    store.save_verdicts("m:1", {PY.name("requests"): HallucinationVerdict.EXISTS})
    assert store.verdicts() == {("m:1", PY.name("requests")): HallucinationVerdict.EXISTS}
    assert store.query("SELECT count(*) FROM mention_verdicts WHERE verdict = 'exists'") == [(2,)]
    assert key.run_id in store.completed_run_ids()
    store.close()


def test_fake_agent_is_deterministic_with_persistent_inventions() -> None:
    agent = FakeAgent(ModelRef("fake-coder:7b", "1" * 64), hallucination_rate=1.0)
    task = "Build a tool that converts GPX tracks to GeoJSON."
    first = agent.choose(task, 1, "python")
    assert first == agent.choose(task, 1, "python")
    persistent = next(n for n in first if "fake" in n)
    assert all(persistent in agent.choose(task, seed, "python") for seed in range(10))
    assert all(
        n.startswith("zzfake") or "fake" not in n for n in agent.choose(task, 3, "javascript")
    )
