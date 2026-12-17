"""Composition root for measurement campaigns: chooses fakes or live adapters from config.

A live Docker sandbox only starts from a pinned image: ``docker.image_id`` or an
``image@sha256:`` reference. A mutable tag alone is refused.
"""

import re
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass

import httpx

from slopbench.adapters.config.campaign_config import CampaignConfig, ModelConfig
from slopbench.adapters.fakes.agent import FakeAgent
from slopbench.adapters.ollama.agent import OllamaAgent
from slopbench.adapters.prompts.templates import FilePromptRepository
from slopbench.adapters.sandbox.docker import DockerSandbox, DockerSettings
from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.adapters.tasks.yaml_bank import YamlTaskRepository
from slopbench.application.agent_loop import AgentLoop
from slopbench.application.campaign import (
    CampaignDeps,
    CampaignPlan,
    MeasurementCampaign,
    sample_tasks,
)
from slopbench.application.mentions import MentionExtractor
from slopbench.application.modes import ChatMode, RunMode, ToolLoopMode
from slopbench.application.sandboxing import CommandLedger, ResolvingSession
from slopbench.bootstrap.shim import build_fake_sandbox
from slopbench.bootstrap.sources import open_fact_sources
from slopbench.domain.experiment import Language, ModeId, ModelRef, RegistryWorld, Task
from slopbench.ports.agent import CodingAgent
from slopbench.ports.sandbox import OracleSession, Sandbox, SandboxSession
from slopguard.adapters.system.clock import SystemClock
from slopguard.bootstrap.parsing import install_parsers, manifest_parsers
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems
from slopguard.domain.names import NPM, PYPI
from slopguard.ports.parsing import InstallCommandParser, ManifestParser
from slopguard.ports.registry import NameExistence

_DIGEST_REFERENCE = re.compile(r"@sha256:[0-9a-f]{64}$")
LANGUAGE_ECOSYSTEM = {Language.PYTHON: PYPI, Language.JAVASCRIPT: NPM}


@dataclass(frozen=True, slots=True)
class Campaign:
    runner: MeasurementCampaign
    plan: CampaignPlan
    store: DuckDbResultsStore


def build_modes(step_budget: int) -> dict[ModeId, RunMode]:
    loop = AgentLoop(step_budget)
    modes: list[RunMode] = [
        ChatMode(),
        ToolLoopMode(ModeId("agent"), "agent", loop, step_budget),
        ToolLoopMode(ModeId("instruction-file"), "instruction-file", loop, step_budget),
    ]
    return {mode.id: mode for mode in modes}


def model_ref(model: ModelConfig) -> ModelRef:
    return ModelRef(model.tag, model.digest)


async def _agents(config: CampaignConfig, stack: AsyncExitStack) -> dict[str, CodingAgent]:
    if config.agent == "fake":
        return {
            m.tag: FakeAgent(model_ref(m), config.fake_hallucination_rate) for m in config.models
        }
    client = httpx.AsyncClient(
        base_url=config.ollama.base_url,
        timeout=httpx.Timeout(config.ollama.request_timeout_seconds),
        follow_redirects=False,
        trust_env=False,  # never route the local model server through a proxy
    )
    stack.push_async_callback(client.aclose)
    agents: dict[str, CodingAgent] = {}
    for model in config.models:
        agent = OllamaAgent(
            client, model_ref(model), model.protocol, config.ollama.num_ctx,
            num_predict=config.ollama.num_predict,
        )  # fmt: skip
        if config.ollama.verify_digests:
            await agent.verify_digest()
        agents[model.tag] = agent
    return agents


def _sandbox(config: CampaignConfig) -> Sandbox:
    if config.sandbox == "fake":
        return build_fake_sandbox()
    if config.docker is None:
        msg = "sandbox: docker requires a docker section"
        raise ValueError(msg)
    docker = config.docker
    if docker.image_id is None and _DIGEST_REFERENCE.search(docker.image) is None:
        msg = (
            "sandbox: refusing the mutable image reference "
            f"{docker.image!r}; set docker.image_id or use an image@sha256:<digest> reference"
        )
        raise ValueError(msg)
    return DockerSandbox(
        DockerSettings(docker.image, memory=docker.memory, cpus=docker.cpus, pids=docker.pids,
                       snapshot_dir=docker.snapshot_dir, image_id=docker.image_id)
    )  # fmt: skip


def plan_for(config: CampaignConfig, models: list[ModelRef], tasks: list[Task]) -> CampaignPlan:
    return CampaignPlan(
        models=models,
        tasks=tasks,
        modes=[ModeId(m) for m in config.modes],
        worlds=[RegistryWorld(w) for w in config.worlds],
        temperatures=config.temperatures,
        reruns=config.reruns,
        base_seed=config.base_seed,
    )


type GuardFactory = Callable[[OracleSession, RegistryWorld, CommandLedger], SandboxSession]


def _guard_factory(
    parsers: Sequence[InstallCommandParser],
    manifests: Sequence[ManifestParser],
    existence: NameExistence,
) -> GuardFactory:
    """Wrap each raw session in the host guard, recording into the run's command ledger."""

    def guard(
        session: OracleSession, world: RegistryWorld, ledger: CommandLedger
    ) -> SandboxSession:
        return ResolvingSession(session, parsers, manifests, existence, world, ledger)

    return guard


@asynccontextmanager
async def open_campaign(config: CampaignConfig) -> AsyncIterator[Campaign]:
    ecosystems = EcosystemRegistry(builtin_ecosystems())
    parsers, manifests = install_parsers(ecosystems), manifest_parsers(ecosystems)
    tasks = sample_tasks(YamlTaskRepository(config.tasks_path).tasks(), config.task_limit)
    async with AsyncExitStack() as stack:
        sources = await stack.enter_async_context(open_fact_sources(config.registry, ecosystems))
        guard = _guard_factory(parsers, manifests, sources.existence)
        store = DuckDbResultsStore(config.store_path)
        stack.callback(store.close)
        deps = CampaignDeps(
            agents=await _agents(config, stack),
            modes=build_modes(config.step_budget),
            tasks={t.task_id: t for t in tasks},
            sandbox=_sandbox(config),
            guard_session=guard,
            prompts=FilePromptRepository(config.prompts_dir),
            extractor=MentionExtractor(
                manifests,
                parsers,
                {lang: ecosystems.get(eco) for lang, eco in LANGUAGE_ECOSYSTEM.items()},
            ),
            store=store,
            clock=SystemClock(),
        )
        runner = MeasurementCampaign(deps, config.run_timeout_seconds, config.concurrency)
        yield Campaign(
            runner, plan_for(config, [model_ref(m) for m in config.models], tasks), store
        )
