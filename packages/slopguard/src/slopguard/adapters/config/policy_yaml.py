"""Policy YAML (safe_load only), validated with pydantic at the edge and mapped to the domain."""

from importlib.resources import files
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from slopguard.domain.ecosystem import EcosystemRegistry
from slopguard.domain.policy import FailureModes, Policy, ResolverModes
from slopguard.domain.risk import Decision, SignalId

MAX_POLICY_BYTES = 256 * 1024


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Thresholds(_Strict):
    warn: float = Field(ge=0, le=1)
    block: float = Field(ge=0, le=1)


class _FailureModes(_Strict):
    on_not_found: Decision = Decision.BLOCK
    on_malicious: Decision = Decision.BLOCK
    on_unavailable: Decision = Decision.WARN


class _ResolverModes(_Strict):
    on_transitive: Decision = Decision.BLOCK
    on_unresolved: Decision = Decision.BLOCK


class _AllowEntry(_Strict):
    ecosystem: str
    name: str


class PolicyFile(_Strict):
    version: Literal[1]
    weights: dict[str, float]
    thresholds: _Thresholds
    failure_modes: _FailureModes = _FailureModes()
    resolver: _ResolverModes = _ResolverModes()
    allow_list: list[_AllowEntry] = Field(default_factory=list)

    def to_policy(self, ecosystems: EcosystemRegistry) -> Policy:
        allow = frozenset(ecosystems.by_text(e.ecosystem).name(e.name) for e in self.allow_list)
        modes = self.failure_modes
        return Policy(
            {SignalId(k): v for k, v in self.weights.items()},
            self.thresholds.warn,
            self.thresholds.block,
            allow,
            FailureModes(modes.on_not_found, modes.on_malicious, modes.on_unavailable),
            ResolverModes(self.resolver.on_transitive, self.resolver.on_unresolved),
        )


def parse_policy(text: str, ecosystems: EcosystemRegistry) -> Policy:
    if len(text.encode()) > MAX_POLICY_BYTES:
        msg = "policy file is too large"
        raise ValueError(msg)
    return PolicyFile.model_validate(yaml.safe_load(text)).to_policy(ecosystems)


def load_policy(path: Path | None, ecosystems: EcosystemRegistry) -> Policy:
    """Load a policy file, or the packaged default when ``path`` is None."""
    if path is None:
        text = files("slopguard.data").joinpath("default_policy.yaml").read_text(encoding="utf-8")
    else:
        text = path.read_text(encoding="utf-8")
    return parse_policy(text, ecosystems)


def dump_policy(policy: Policy, header: str = "") -> str:
    """Serialise a policy back to the file format (comments in ``header`` are prefixed)."""
    modes = policy.failure_modes
    document = {
        "version": 1,
        "weights": {str(k): round(v, 6) for k, v in sorted(policy.weights.items())},
        "thresholds": {"warn": policy.warn_threshold, "block": policy.block_threshold},
        "failure_modes": {
            "on_not_found": modes.on_not_found.value,
            "on_malicious": modes.on_malicious.value,
            "on_unavailable": modes.on_unavailable.value,
        },
        "resolver": {
            "on_transitive": policy.resolver.on_transitive.value,
            "on_unresolved": policy.resolver.on_unresolved.value,
        },
        "allow_list": [
            {"ecosystem": str(n.ecosystem), "name": n.value}
            for n in sorted(policy.allow_list, key=lambda n: (str(n.ecosystem), n.value))
        ],
    }
    comments = "".join(f"# {line}\n" for line in header.splitlines())
    return comments + yaml.safe_dump(document, sort_keys=False)
