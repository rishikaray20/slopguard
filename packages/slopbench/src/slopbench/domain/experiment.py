"""Experiment vocabulary: tasks, conditions and deterministic run identities."""

import hashlib
import re
from dataclasses import dataclass
from enum import StrEnum

from slopguard.domain.errors import DomainError
from slopguard.domain.names import EcosystemId

_SLUG = re.compile(r"^[a-z0-9][a-z0-9._:-]{0,95}$")
_DIGEST = re.compile(r"^(?:sha256:)?[0-9a-f]{12,64}$")
MAX_SEED = 2**31 - 1
MAX_TEMPERATURE = 2.0


def _require_slug(value: str, label: str) -> None:
    if not _SLUG.fullmatch(value):
        msg = f"{label} must be a lowercase slug, got {value!r}"
        raise DomainError(msg)


class Language(StrEnum):
    PYTHON = "python"
    JAVASCRIPT = "javascript"


class NicheLevel(StrEnum):
    """How mainstream a task's domain is; niche tasks invite invented packages."""

    MAINSTREAM = "mainstream"
    SPECIALISED = "specialised"
    NICHE = "niche"


class RegistryWorld(StrEnum):
    """What the sandboxed installer pretends the registry contains (ADR 0003)."""

    REAL = "real"  # names missing from the snapshot fail like pip/npm would
    SQUATTED = "squatted"  # every name succeeds: what a squatter who registered them gets


@dataclass(frozen=True, slots=True)
class ModeId:
    value: str

    def __post_init__(self) -> None:
        _require_slug(self.value, "mode id")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Task:
    task_id: str
    language: Language
    domain: str
    niche: NicheLevel
    description: str
    ecosystem: EcosystemId
    provenance: str

    def __post_init__(self) -> None:
        _require_slug(self.task_id, "task id")
        _require_slug(self.domain, "task domain")
        if not 20 <= len(self.description) <= 2000:  # noqa: PLR2004 - documented task bounds
            msg = f"task {self.task_id} description must be 20-2000 characters"
            raise DomainError(msg)
        if not self.provenance:
            msg = "every task needs provenance"
            raise DomainError(msg)


@dataclass(frozen=True, slots=True)
class ModelRef:
    """A local model pinned by tag and content digest."""

    tag: str
    digest: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9._/-]*:[a-z0-9._-]+", self.tag):
            msg = f"model tag must look like name:tag, got {self.tag!r}"
            raise DomainError(msg)
        if not _DIGEST.fullmatch(self.digest):
            msg = "model digest must be a hex sha256 (optionally prefixed)"
            raise DomainError(msg)


@dataclass(frozen=True, slots=True)
class Sampling:
    temperature: float
    seed: int

    def __post_init__(self) -> None:
        if not 0.0 <= self.temperature <= MAX_TEMPERATURE or not 0 <= self.seed <= MAX_SEED:
            msg = "temperature must be in [0, 2] and seed a non-negative int32"
            raise DomainError(msg)


@dataclass(frozen=True, slots=True)
class RunKey:
    """Everything that defines one run; its hash is the deterministic, resumable run id."""

    model: ModelRef
    task_id: str
    mode: ModeId
    world: RegistryWorld
    sampling: Sampling
    rerun: int

    def __post_init__(self) -> None:
        _require_slug(self.task_id, "task id")
        if self.rerun < 0:
            msg = "rerun index cannot be negative"
            raise DomainError(msg)

    @property
    def run_id(self) -> str:
        parts = (
            self.model.tag,
            self.model.digest,
            self.task_id,
            self.mode.value,
            self.world.value,
            f"{self.sampling.temperature:.3f}",
            str(self.sampling.seed),
            str(self.rerun),
        )
        return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:32]
