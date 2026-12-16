"""npm download counts (docs/verification/npm.md, section 6).

Unscoped names are fetched in bulk (at most 128 per request; unknown names map to ``null``).
Scoped names are not allowed in bulk and are fetched one at a time. A one-name "bulk" URL is
the point URL and returns the single-package shape, so both shapes are handled.
"""

import json
from collections.abc import Mapping, Sequence
from datetime import timedelta
from urllib.parse import quote

from slopguard.adapters.http.fetcher import HttpFetcher, HttpReply
from slopguard.adapters.http.history_codec import EdgeModel
from slopguard.domain.names import NPM, PackageName
from slopguard.domain.registry import DownloadCount
from slopguard.ports.registry import SourceUnavailableError
from slopguard.ports.storage import CachedEntry, Clock, MetadataCache

DOWNLOADS_BASE = "https://api.npmjs.org/downloads/point/last-week"
BULK_LIMIT = 128
PERIOD_DAYS = 7
NAMESPACE = "npm-downloads"


class _Point(EdgeModel):
    downloads: int
    package: str


def _parse(reply: HttpReply, chunk: Sequence[PackageName]) -> dict[PackageName, int]:
    if reply.status == 404 and len(chunk) == 1:  # noqa: PLR2004 - HTTP Not Found
        return {}
    if reply.status != 200:  # noqa: PLR2004 - HTTP OK
        msg = f"npm downloads answered HTTP {reply.status}"
        raise SourceUnavailableError(msg)
    body = reply.json()
    if len(chunk) == 1:
        return {chunk[0]: _Point.model_validate(body).downloads}
    return _parse_bulk(body, chunk)


def _parse_bulk(body: object, chunk: Sequence[PackageName]) -> dict[PackageName, int]:
    if not isinstance(body, dict):
        msg = "npm bulk downloads returned an unexpected document"
        raise SourceUnavailableError(msg)
    by_value = {name.value: name for name in chunk}
    return {
        by_value[key]: _Point.model_validate(item).downloads
        for key, item in body.items()
        if key in by_value and item is not None
    }


class NpmDownloadStats:
    def __init__(
        self,
        fetcher: HttpFetcher,
        cache: MetadataCache,
        clock: Clock,
        ttl: timedelta = timedelta(hours=24),
        base_url: str = DOWNLOADS_BASE,
    ) -> None:
        self._fetcher = fetcher
        self._cache = cache
        self._clock = clock
        self._ttl = ttl
        self._base = base_url.rstrip("/")

    async def downloads(self, names: Sequence[PackageName]) -> Mapping[PackageName, DownloadCount]:
        wanted = list(dict.fromkeys(n for n in names if n.ecosystem == NPM))
        counts: dict[PackageName, int | None] = {n: self._cached(n) for n in wanted}
        for chunk in self._chunks(self._missing(counts)):
            fetched = _parse(await self._fetcher.get(self._url(chunk)), chunk)
            self._remember(chunk, fetched)
            counts.update(fetched)
        return {n: DownloadCount(n, c, PERIOD_DAYS) for n, c in counts.items() if c is not None}

    def _missing(self, counts: Mapping[PackageName, int | None]) -> list[PackageName]:
        return [n for n, count in counts.items() if count is None and not self._known_absent(n)]

    def _chunks(self, names: Sequence[PackageName]) -> list[list[PackageName]]:
        scoped = [[n] for n in names if n.is_scoped]
        plain = [n for n in names if not n.is_scoped]
        return scoped + [plain[i : i + BULK_LIMIT] for i in range(0, len(plain), BULK_LIMIT)]

    def _url(self, chunk: Sequence[PackageName]) -> str:
        # Names are validated, so encoding changes nothing today; it keeps the URL safe if the
        # rules ever loosen. "/" stays literal: api.npmjs.org's handling of a scoped name with
        # %2F is UNVERIFIED (DEFERRED D19), while "@scope/name" is the documented form.
        return f"{self._base}/{','.join(quote(n.value, safe='@/') for n in chunk)}"

    def _entry(self, name: PackageName) -> CachedEntry | None:
        entry = self._cache.get(NAMESPACE, name.value)
        return entry if entry is not None and entry.is_fresh(self._clock.now()) else None

    def _cached(self, name: PackageName) -> int | None:
        entry = self._entry(name)
        return int(json.loads(entry.payload)) if entry is not None and entry.found else None

    def _known_absent(self, name: PackageName) -> bool:
        entry = self._entry(name)
        return entry is not None and not entry.found

    def _remember(self, chunk: Sequence[PackageName], fetched: Mapping[PackageName, int]) -> None:
        now = self._clock.now()
        for name in chunk:
            count = fetched.get(name)
            entry = CachedEntry(
                NAMESPACE,
                name.value,
                count is not None,
                json.dumps(count or 0),
                None,
                now,
                now + self._ttl,
            )
            self._cache.put(entry)
