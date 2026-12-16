"""Route per-name lookups to the adapter registered for the name's ecosystem."""

import asyncio
from collections.abc import Mapping, Sequence

from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.registry import DownloadCount, Existence, PackageHistory
from slopguard.ports.registry import DownloadStats, NameExistence, ReleaseHistory


class EcosystemRouter:
    """Implements NameExistence and ReleaseHistory over one adapter per ecosystem.

    An ecosystem with no adapter answers UNKNOWN / None: unknown is never "not found".
    """

    def __init__(
        self,
        existence: Mapping[EcosystemId, NameExistence],
        histories: Mapping[EcosystemId, ReleaseHistory] | None = None,
    ) -> None:
        self._existence = existence
        self._histories = histories or {}

    async def exists(self, name: PackageName) -> Existence:
        adapter = self._existence.get(name.ecosystem)
        return Existence.UNKNOWN if adapter is None else await adapter.exists(name)

    async def history(self, name: PackageName) -> PackageHistory | None:
        adapter = self._histories.get(name.ecosystem)
        return None if adapter is None else await adapter.history(name)


class DownloadRouter:
    """Implements DownloadStats over one source per ecosystem (one batch per ecosystem)."""

    def __init__(self, sources: Mapping[EcosystemId, DownloadStats]) -> None:
        self._sources = sources

    async def downloads(self, names: Sequence[PackageName]) -> Mapping[PackageName, DownloadCount]:
        groups: dict[EcosystemId, list[PackageName]] = {}
        for name in names:
            if name.ecosystem in self._sources:
                groups.setdefault(name.ecosystem, []).append(name)
        answers = await asyncio.gather(*(self._sources[e].downloads(n) for e, n in groups.items()))
        return {name: count for answer in answers for name, count in answer.items()}
