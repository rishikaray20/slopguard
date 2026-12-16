"""Typed campaign configuration (pydantic at the edge; YAML read with safe_load only)."""

from datetime import date
from ipaddress import ip_address
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

CONTACT_PLACEHOLDER = "CONTACT-EMAIL-NOT-CONFIGURED"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ModelConfig(_Strict):
    tag: str
    digest: str
    release_date: date | None = None  # None: UNVERIFIED, the REGISTERED_AFTER verdict is disabled
    protocol: Literal["native", "json"] = "native"


class OllamaConfig(_Strict):
    base_url: str = "http://127.0.0.1:11434"
    num_ctx: int = Field(8192, ge=2048, le=131072)
    num_predict: int = Field(4096, ge=64, le=32768)  # generation cap per reply (tokens)
    request_timeout_seconds: float = Field(300.0, gt=0, le=3600)
    verify_digests: bool = True

    @field_validator("base_url")
    @classmethod
    def _loopback_only(cls, value: str) -> str:
        parts = urlsplit(value)
        host = parts.hostname or ""
        try:
            loopback = host == "localhost" or ip_address(host).is_loopback
        except ValueError:
            loopback = False
        if parts.scheme != "http" or not loopback or parts.username or parts.password:
            msg = "ollama.base_url must be plain http on a loopback address"
            raise ValueError(msg)
        return value.rstrip("/")


class DockerConfig(_Strict):
    image: str
    memory: str = "512m"
    cpus: str = "1.0"
    pids: int = Field(128, ge=16, le=4096)
    snapshot_dir: Path | None = None
    # Required for a live campaign unless ``image`` is an ``@sha256:`` reference (DEFERRED D2).
    image_id: str | None = Field(None, pattern=r"^sha256:[0-9a-f]{64}$")


class RegistryConfig(_Strict):
    mode: Literal["fake", "live"] = "fake"
    cache_path: Path = Path("data/cache/registry.sqlite")
    popularity_path: Path = Path("data/cache/popularity.sqlite")
    contact: str = CONTACT_PLACEHOLDER

    @property
    def contact_configured(self) -> bool:
        return self.contact != CONTACT_PLACEHOLDER and "@" in self.contact


class CampaignConfig(_Strict):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,40}$")
    store_path: Path
    tasks_path: Path = Path("tasks/tasks.v1.yaml")
    prompts_dir: Path = Path("prompts")
    agent: Literal["fake", "ollama"] = "fake"
    sandbox: Literal["fake", "docker"] = "fake"
    ollama: OllamaConfig = OllamaConfig()
    docker: DockerConfig | None = None
    registry: RegistryConfig = RegistryConfig()
    models: tuple[ModelConfig, ...] = Field(min_length=1)
    modes: tuple[str, ...] = ("chat", "agent", "instruction-file")
    worlds: tuple[Literal["real", "squatted"], ...] = ("real", "squatted")
    temperatures: tuple[float, ...] = (0.0, 0.7)
    reruns: int = Field(3, ge=1, le=50)
    base_seed: int = Field(1000, ge=0, le=2**31 - 100)
    step_budget: int = Field(12, ge=2, le=100)
    run_timeout_seconds: float = Field(600.0, gt=0, le=7200)
    concurrency: int = Field(1, ge=1, le=16)
    task_limit: int | None = Field(None, ge=1)
    fake_hallucination_rate: float = Field(0.35, ge=0, le=1)
    labelled_path: Path = Path("withheld/labelled/labelled-set.jsonl")
    results_dir: Path = Path("results")
    withheld_dir: Path = Path("withheld")
    paper_generated_dir: Path = Path("paper/generated")
    policy_path: Path | None = None  # guard policy to evaluate (default: the packaged one)
    popular_per_ecosystem: int = Field(200, ge=1, le=10_000)


def load_campaign_config(path: Path) -> CampaignConfig:
    with path.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    return CampaignConfig.model_validate(raw)
