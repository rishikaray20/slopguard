"""Typosquat search: rapidfuzz against popular names, prefiltered by length band.

The index is built once per process. For each query, only names whose length is within
``max_length_delta`` are scored, and ``score_cutoff`` lets rapidfuzz stop early.
"""

from collections import defaultdict
from collections.abc import Sequence

from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

from slopguard.domain.names import EcosystemId, PackageName
from slopguard.ports.registry import PopularityIndex
from slopguard.ports.similarity import SimilarName


def _tokens(value: str) -> str:
    return (
        value.removeprefix("@")
        .replace("/", " ")
        .replace("-", " ")
        .replace("_", " ")
        .replace(".", " ")
    )


class RapidfuzzSimilarity:
    """Implements SimilarNames."""

    def __init__(
        self,
        popularity: PopularityIndex,
        ecosystems: Sequence[EcosystemId],
        max_length_delta: int = 2,
        score_cutoff: float = 80.0,
    ) -> None:
        self._delta = max_length_delta
        self._cutoff = score_cutoff
        self._bands: dict[EcosystemId, dict[int, list[tuple[str, int]]]] = {}
        for ecosystem in ecosystems:
            bands: dict[int, list[tuple[str, int]]] = defaultdict(list)
            for entry in popularity.entries(ecosystem):
                bands[len(entry.name.value)].append((entry.name.value, entry.rank))
            self._bands[ecosystem] = dict(bands)

    def nearest(self, name: PackageName, limit: int = 3) -> Sequence[SimilarName]:
        bands = self._bands.get(name.ecosystem, {})
        size = len(name.value)
        candidates = [
            c for d in range(-self._delta, self._delta + 1) for c in bands.get(size + d, [])
        ]
        scored = [
            self._score(name, value, rank) for value, rank in candidates if value != name.value
        ]
        hits = [s for s in scored if s is not None]
        hits.sort(key=lambda s: (-s.similarity, s.rank))
        return hits[:limit]

    def _score(self, name: PackageName, value: str, rank: int) -> SimilarName | None:
        edit = Levenshtein.distance(name.value, value, score_cutoff=self._delta)
        token = fuzz.token_sort_ratio(
            _tokens(name.value), _tokens(value), score_cutoff=self._cutoff
        )
        if edit > self._delta and token == 0:
            return None
        similarity = max(token, 100.0 * (1 - edit / max(len(value), 1))) / 100.0
        return SimilarName(PackageName(name.ecosystem, value), round(similarity, 4), edit, rank)
