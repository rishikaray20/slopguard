from sg_support import NOW

from slopguard.adapters.memory.fakes import InMemoryRegistry
from slopguard.application.routing import EcosystemRouter
from slopguard.domain.ecosystem import NpmEcosystem, PyPIEcosystem
from slopguard.domain.names import NPM, PYPI
from slopguard.domain.registry import Existence, PackageHistory, Release

PY, JS = PyPIEcosystem(), NpmEcosystem()


async def test_router_dispatches_by_ecosystem_and_unknown_is_not_not_found() -> None:
    requests = PY.name("requests")
    history = PackageHistory(requests, (Release(NOW, "1.0"),), 1, NOW)
    pypi = InMemoryRegistry({requests: history})
    router = EcosystemRouter({PYPI: pypi}, {PYPI: pypi})
    assert await router.exists(requests) is Existence.EXISTS
    assert await router.exists(PY.name("nope")) is Existence.NOT_FOUND
    assert await router.exists(JS.name("express")) is Existence.UNKNOWN
    assert await router.history(requests) == history
    assert await router.history(JS.name("express")) is None
    assert NPM != PYPI
