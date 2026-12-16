"""Composition root for measurement campaigns: chooses fakes or live adapters from config."""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version

import httpx

from slopbench.adapters.config.campaign_config import CampaignConfig, ModelConfig
from slopbench.adapters.fakes.agent import FakeAgent, fake_registry_names
from slopbench.adapters.ollama.agent import OllamaAgent
from slopbench.adapters.prompts.templates import FilePromptRepository
from slopbench.adapters.sandbox.docker import DockerSandbox, DockerSettings
from slopbench.adapters.store.duckdb_store import DuckDbResultsStore
from slopbench.adapters.tasks.yaml_bank import YamlTaskRepository
from slopbench.application.agent_loop import AgentLoop
from slopbench.application.campaign import CampaignDeps, CampaignPlan, MeasurementCampaign
from slopbench.application.mentions import MentionExtractor
from slopbench.application.modes import ChatMode, RunMode, ToolLoopMode
from slopbench.application.sandboxing import ResolvingSession
from slopbench.bootstrap.shim import build_fake_sandbox
from slopbench.domain.experiment import Language, ModeId, ModelRef, RegistryWorld, Task
from slopbench.ports.agent import CodingAgent
from slopbench.ports.sandbox import OracleSession, Sandbox, SandboxSession
from slopguard.adapters.http.fetcher import HttpSettings
from slopguard.adapters.memory.fakes import InMemoryRegistry
from slopguard.adapters.system.clock import SystemClock
from slopguard.bootstrap.parsing import install_parsers, manifest_parsers
from slopguard.bootstrap.registries import live_registries, user_agent
from slopguard.domain.ecosystem import EcosystemRegistry, builtin_ecosystems
from slopguard.domain.names import NPM, PYPI, PackageName
from slopguard.domain.registry import PackageHistory, Release
from slopguard.ports.registry import NameExistence

FAKE_EPOCH = datetime(2015, 1, 1, tzinfo=UTC)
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


def fake_existence(ecosystems: EcosystemRegistry) -> InMemoryRegistry:
    """Build the fake world, where exactly the names FakeAgent treats as real exist."""
    histories: dict[PackageName, PackageHistory] = {}
    for language, names in fake_registry_names().items():
        ecosystem = ecosystems.get(LANGUAGE_ECOSYSTEM[Language(language)])
        for raw in names:
            name = ecosystem.name(raw)
            histories[name] = PackageHistory(name, (Release(FAKE_EPOCH, "1.0.0"),), 1, FAKE_EPOCH)
    return InMemoryRegistry(histories)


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
        agent = OllamaAgent(client, model_ref(model), model.protocol, config.ollama.num_ctx)
        if config.ollama.verify_digests:
            await agent.verify_digest()
        agents[model.tag] = agent
    return agents


def _existence(
    config: CampaignConfig, ecosystems: EcosystemRegistry, stack: AsyncExitStack
) -> NameExistence:
    if config.registry.mode == "fake":
        return fake_existence(ecosystems)
    if not config.registry.contact_configured:
        msg = (
            "registry.contact must be a real address before querying live registries (DEFERRED.md)"
        )
        raise ValueError(msg)
    settings = HttpSettings(user_agent(version("slopguard"), config.registry.contact))
    live = live_registries(config.registry.cache_path, settings, SystemClock())
    stack.push_async_callback(live.aclose)
    return live.router()


def _sandbox(config: CampaignConfig) -> Sandbox:
    if config.sandbox == "fake":
        return build_fake_sandbox()
    if config.docker is None:
        msg = "sandbox: docker requires a docker section"
        raise ValueError(msg)
    docker = config.docker
    return DockerSandbox(
        DockerSettings(docker.image, memory=docker.memory, cpus=docker.cpus, pids=docker.pids,
                       snapshot_dir=docker.snapshot_dir)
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


@asynccontextmanager
async def open_campaign(config: CampaignConfig) -> AsyncIterator[Campaign]:
    ecosystems = EcosystemRegistry(builtin_ecosystems())
    parsers, manifests = install_parsers(ecosystems), manifest_parsers(ecosystems)
    tasks = list(YamlTaskRepository(config.tasks_path).tasks())[: config.task_limit]
    async with AsyncExitStack() as stack:
        existence = _existence(config, ecosystems, stack)

        def guard(session: OracleSession) -> SandboxSession:
            return ResolvingSession(session, parsers, manifests, existence, session)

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
