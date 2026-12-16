"""Labelled names for evaluating the guard: four strata, split into dev/test by task."""

import hashlib
from dataclasses import dataclass
from enum import StrEnum

from slopguard.domain.errors import DomainError
from slopguard.domain.names import PackageName


class Stratum(StrEnum):
    POPULAR = "popular-real"  # widely used packages: must never be blocked
    LONG_TAIL = "long-tail-real"  # real but obscure packages agents use: false-block risk
    HALLUCINATED = "hallucinated"  # not found, or registered only after the model's release
    MALICIOUS = "malicious"  # known-malicious (OSV MAL- advisory)

    @property
    def risky(self) -> bool:
        return self in {Stratum.HALLUCINATED, Stratum.MALICIOUS}


class Split(StrEnum):
    DEV = "dev"  # weights and thresholds are fitted here only
    TEST = "test"  # touched once, for the reported numbers


def split_for(group: str, test_share: float = 0.5) -> Split:
    """Deterministic split of a group (a task id, or a name for names no task produced)."""
    if not 0.0 < test_share < 1.0:
        msg = "test share must be strictly between 0 and 1"
        raise DomainError(msg)
    bucket = int.from_bytes(hashlib.sha256(group.encode()).digest()[:4], "big") / 2**32
    return Split.TEST if bucket < test_share else Split.DEV


@dataclass(frozen=True, slots=True)
class LabelledName:
    name: PackageName
    stratum: Stratum
    split: Split
    group: str  # the task id the split was derived from, or "name:<ecosystem>/<name>"

    @property
    def risky(self) -> bool:
        return self.stratum.risky
