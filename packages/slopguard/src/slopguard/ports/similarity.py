"""Name-similarity port used by the typosquat signal."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from slopguard.domain.names import PackageName


@dataclass(frozen=True, slots=True)
class SimilarName:
    name: PackageName
    similarity: float  # 0..1, max of token similarity and normalised edit similarity
    edit_distance: int
    rank: int


class SimilarNames(Protocol):
    def nearest(self, name: PackageName, limit: int = 3) -> Sequence[SimilarName]:
        """Return popular names that look like ``name`` (excluding ``name`` itself)."""
        ...
