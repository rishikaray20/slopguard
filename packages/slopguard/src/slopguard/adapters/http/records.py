"""Cache-first lookup of per-package registry documents, shared by registry adapters.

Raw registry documents can be many megabytes; adapters summarise them into a compact JSON
payload before caching, so the cache never stores raw untrusted bytes. Each lookup makes at
most one request per (namespace, key) per TTL; stale entries revalidate with their ETag;
not-found answers are cached with a shorter TTL.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta

from slopguard.adapters.http.fetcher import Conditional, HttpFetcher, HttpReply
from slopguard.adapters.http.history_codec import decode_history
from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.registry import Existence, PackageHistory
from slopguard.ports.registry import SourceUnavailableError
from slopguard.ports.storage import CachedEntry, Clock, MetadataCache

NOT_FOUND_STATUSES = frozenset({404, 410})

type Summariser = Callable[[object], Mapping[str, object]]


@dataclass(frozen=True, slots=True)
class CachePolicy:
    ttl: timedelta = timedelta(hours=24)
    negative_ttl: timedelta = timedelta(hours=1)


@dataclass(frozen=True, slots=True)
class Lookup:
    found: bool
    payload: Mapping[str, object]


class CachedDocumentSource:
    def __init__(
        self,
        fetcher: HttpFetcher,
        cache: MetadataCache,
        clock: Clock,
        namespace: str,
        policy: CachePolicy | None = None,
    ) -> None:
        self._fetcher = fetcher
        self._cache = cache
        self._clock = clock
        self._namespace = namespace
        self._policy = policy or CachePolicy()

    async def load(
        self,
        key: str,
        url: str,
        summarise: Summariser,
        headers: Mapping[str, str] | None = None,
    ) -> Lookup:
        cached = self._cache.get(self._namespace, key)
        if cached is not None and cached.is_fresh(self._clock.now()):
            return _as_lookup(cached)
        conditional = Conditional(cached.etag) if cached and cached.found else None
        reply = await self._fetcher.get(url, headers=headers, conditional=conditional)
        return self._store(key, reply, cached, summarise)

    def _store(
        self, key: str, reply: HttpReply, cached: CachedEntry | None, summarise: Summariser
    ) -> Lookup:
        if reply.status == 304 and cached is not None:  # noqa: PLR2004 - HTTP Not Modified
            return self._save(key, found=True, payload=cached.payload, etag=cached.etag)
        if reply.status in NOT_FOUND_STATUSES:
            return self._save(key, found=False, payload="{}", etag=None)
        if reply.status != 200:  # noqa: PLR2004 - HTTP OK
            msg = f"{self._namespace} answered HTTP {reply.status}"
            raise SourceUnavailableError(msg)
        try:
            summary = summarise(reply.json())
        except (ValueError, TypeError) as exc:
            msg = f"{self._namespace} returned an unexpected document"
            raise SourceUnavailableError(msg) from exc
        return self._save(key, found=True, payload=_dump(summary), etag=reply.etag)

    def _save(self, key: str, *, found: bool, payload: str, etag: str | None) -> Lookup:
        now = self._clock.now()
        ttl = self._policy.ttl if found else self._policy.negative_ttl
        entry = CachedEntry(self._namespace, key, found, payload, etag, now, now + ttl)
        self._cache.put(entry)
        return _as_lookup(entry)


def _dump(summary: Mapping[str, object]) -> str:
    return json.dumps(summary, separators=(",", ":"), sort_keys=True)


def _as_lookup(entry: CachedEntry) -> Lookup:
    loaded = json.loads(entry.payload)
    if not isinstance(loaded, dict):
        msg = "corrupt cache entry"
        raise SourceUnavailableError(msg)
    return Lookup(entry.found, loaded)


class DocumentRegistry:
    """NameExistence + ReleaseHistory backed by one cached document per package.

    Registry adapters supply only what differs: the ecosystem, the URL for a name, request
    headers and the summariser that turns the registry's document into a history payload.
    """

    def __init__(
        self,
        source: CachedDocumentSource,
        ecosystem: EcosystemId,
        locate: Callable[[PackageName], str],
        summarise: Summariser,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        self._source = source
        self._ecosystem = ecosystem
        self._locate = locate
        self._summarise = summarise
        self._headers = dict(headers or {})

    async def exists(self, name: PackageName) -> Existence:
        try:
            lookup = await self._load(name)
        except SourceUnavailableError:
            return Existence.UNKNOWN
        return Existence.EXISTS if lookup.found else Existence.NOT_FOUND

    async def history(self, name: PackageName) -> PackageHistory | None:
        lookup = await self._load(name)
        return decode_history(name, lookup.payload) if lookup.found else None

    async def _load(self, name: PackageName) -> Lookup:
        if name.ecosystem != self._ecosystem:
            msg = f"{self._ecosystem} adapter asked about {name}"
            raise SourceUnavailableError(msg)
        return await self._source.load(
            name.value, self._locate(name), self._summarise, self._headers
        )
