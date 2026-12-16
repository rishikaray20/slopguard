"""Route per-name lookups to the adapter registered for the name's ecosystem."""

from collections.abc import Mapping

from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.registry import Existence, PackageHistory
from slopguard.ports.registry import NameExistence, ReleaseHistory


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
