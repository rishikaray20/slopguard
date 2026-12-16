"""Popularity sources (docs/verification/popularity.md, npm-search.md).

* PyPI: hugovk's monthly top-15,000 dump (``rows[*].project`` already PEP 503 normalised,
  ``rows[*].download_count`` over 30 days).
* npm: no official top-N list exists; the index is seeded from registry search pages, which
  carry ``downloads.weekly`` per result.
"""

import sqlite3
from collections.abc import Iterable, Sequence

from pydantic import Field

from slopguard.adapters.http.fetcher import HttpFetcher
from slopguard.adapters.http.history_codec import EdgeModel
from slopguard.domain.ecosystem import Ecosystem
from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.registry import DownloadCount, PopularityEntry
from slopguard.ports.registry import SourceUnavailableError

TOP_PYPI_URL = "https://hugovk.dev/top-pypi-packages/top-pypi-packages.min.json"
NPM_SEARCH_URL = "https://registry.npmjs.org/-/v1/search"
NPM_PAGE_SIZE = 250
TOP_PYPI_PERIOD_DAYS = 30


class _Row(EdgeModel):
    project: str
    download_count: int


class _TopPypi(EdgeModel):
    rows: list[_Row]


class _Downloads(EdgeModel):
    weekly: int = 0


class _Package(EdgeModel):
    name: str


class _SearchObject(EdgeModel):
    package: _Package
    downloads: _Downloads = Field(default_factory=_Downloads)


class _SearchPage(EdgeModel):
    objects: list[_SearchObject]


def _ranked(pairs: Iterable[tuple[PackageName, int]]) -> list[PopularityEntry]:
    best: dict[PackageName, int] = {}
    for name, count in pairs:
        best[name] = max(count, best.get(name, 0))
    ordered = sorted(best.items(), key=lambda item: (-item[1], item[0].value))
    return [PopularityEntry(name, rank, count) for rank, (name, count) in enumerate(ordered, 1)]


def parse_top_pypi(body: object, ecosystem: Ecosystem) -> list[PopularityEntry]:
    rows = _TopPypi.model_validate(body).rows
    return _ranked(
        (ecosystem.name(r.project), r.download_count) for r in rows if ecosystem.is_valid(r.project)
    )


def parse_npm_search(bodies: Sequence[object], ecosystem: Ecosystem) -> list[PopularityEntry]:
    objects = [o for body in bodies for o in _SearchPage.model_validate(body).objects]
    return _ranked(
        (ecosystem.name(o.package.name), o.downloads.weekly)
        for o in objects
        if ecosystem.is_valid(o.package.name)
    )


async def _get_json(fetcher: HttpFetcher, url: str) -> object:
    reply = await fetcher.get(url, headers={"Accept": "application/json"})
    if reply.status != 200:  # noqa: PLR2004 - HTTP OK
        msg = f"popularity source answered HTTP {reply.status}"
        raise SourceUnavailableError(msg)
    return reply.json()


async def fetch_top_pypi(
    fetcher: HttpFetcher, ecosystem: Ecosystem, url: str = TOP_PYPI_URL
) -> list[PopularityEntry]:
    return parse_top_pypi(await _get_json(fetcher, url), ecosystem)


async def fetch_npm_popular(
    fetcher: HttpFetcher, ecosystem: Ecosystem, queries: Sequence[str], pages: int = 4
) -> list[PopularityEntry]:
    """Collect search pages for each seed query (size 250, ``popularity=1.0``)."""
    bodies = []
    for query in queries:
        for page in range(pages):
            params = f"text={query}&size={NPM_PAGE_SIZE}&from={page * NPM_PAGE_SIZE}&popularity=1.0"
            bodies.append(await _get_json(fetcher, f"{NPM_SEARCH_URL}?{params}"))
    return parse_npm_search(bodies, ecosystem)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS popularity (
    ecosystem TEXT NOT NULL,
    name      TEXT NOT NULL,
    rank      INTEGER NOT NULL,
    downloads INTEGER NOT NULL,
    period    INTEGER NOT NULL,
    PRIMARY KEY (ecosystem, name)
) WITHOUT ROWID;
"""


class SqlitePopularityStore:
    """Persisted popularity lists; loads into an in-memory index once per process."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._db = connection
        self._db.executescript(_SCHEMA)

    def replace(
        self, ecosystem: EcosystemId, entries: Sequence[PopularityEntry], period: int
    ) -> None:
        eco = str(ecosystem)
        with self._db:
            self._db.execute("BEGIN")
            self._db.execute("DELETE FROM popularity WHERE ecosystem = ?", (eco,))
            self._db.executemany(
                "INSERT INTO popularity VALUES (?, ?, ?, ?, ?)",
                ((eco, e.name.value, e.rank, e.downloads, period) for e in entries),
            )

    def load(self) -> "InMemoryPopularity":
        rows = self._db.execute(
            "SELECT ecosystem, name, rank, downloads, period FROM popularity "
            "ORDER BY ecosystem, rank"
        ).fetchall()
        entries = [
            (PopularityEntry(PackageName(EcosystemId(eco), name), rank, downloads), period)
            for eco, name, rank, downloads, period in rows
        ]
        return InMemoryPopularity(entries)


class InMemoryPopularity:
    """Implements PopularityIndex, and DownloadStats for names in the list."""

    def __init__(self, entries: Iterable[tuple[PopularityEntry, int]]) -> None:
        self._by_name: dict[PackageName, tuple[PopularityEntry, int]] = {}
        self._by_ecosystem: dict[EcosystemId, list[PopularityEntry]] = {}
        for entry, period in entries:
            self._by_name[entry.name] = (entry, period)
            self._by_ecosystem.setdefault(entry.name.ecosystem, []).append(entry)

    def entries(self, ecosystem: EcosystemId) -> Sequence[PopularityEntry]:
        return self._by_ecosystem.get(ecosystem, [])

    def rank(self, name: PackageName) -> int | None:
        found = self._by_name.get(name)
        return found[0].rank if found else None

    async def downloads(self, names: Sequence[PackageName]) -> dict[PackageName, DownloadCount]:
        return {
            name: DownloadCount(name, entry.downloads, period)
            for name in names
            if (found := self._by_name.get(name)) is not None
            for entry, period in [found]
        }
