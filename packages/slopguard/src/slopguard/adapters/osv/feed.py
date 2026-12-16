"""OpenSSF malicious-packages via OSV ``querybatch`` (docs/verification/osv.md).

Package-only queries (name + ecosystem, no version) are accepted and return every advisory
for the package, including ordinary vulnerabilities, so only ``MAL-`` ids are kept. Results
come back in input order with ``{}`` for no match. Answers are cached per name.
"""

import json
from collections.abc import Mapping, Sequence
from datetime import timedelta

from pydantic import Field

from slopguard.adapters.http.fetcher import HttpFetcher
from slopguard.adapters.http.history_codec import EdgeModel
from slopguard.domain.names import EcosystemId, PackageName
from slopguard.domain.registry import MaliciousRecord
from slopguard.ports.registry import SourceUnavailableError
from slopguard.ports.storage import CachedEntry, Clock, MetadataCache

QUERYBATCH_URL = "https://api.osv.dev/v1/querybatch"
BATCH_SIZE = 500  # documented maximum is 1000; stay well inside it
MALICIOUS_PREFIX = "MAL-"
NAMESPACE = "osv-mal"


class _Vuln(EdgeModel):
    id: str


class _Result(EdgeModel):
    vulns: list[_Vuln] = Field(default_factory=list)


class _Batch(EdgeModel):
    results: list[_Result]


def _records(name: PackageName, ids: Sequence[str]) -> tuple[MaliciousRecord, ...]:
    return tuple(MaliciousRecord(advisory_id, name) for advisory_id in ids)


class OsvMaliciousFeed:
    def __init__(
        self,
        fetcher: HttpFetcher,
        cache: MetadataCache,
        clock: Clock,
        osv_ecosystems: Mapping[EcosystemId, str],
        ttl: timedelta = timedelta(hours=6),
        url: str = QUERYBATCH_URL,
    ) -> None:
        self._fetcher = fetcher
        self._cache = cache
        self._clock = clock
        self._osv = dict(osv_ecosystems)
        self._ttl = ttl
        self._url = url

    async def lookup(
        self, names: Sequence[PackageName]
    ) -> Mapping[PackageName, tuple[MaliciousRecord, ...]]:
        unique = list(dict.fromkeys(n for n in names if n.ecosystem in self._osv))
        ids = self._from_cache(unique)
        missing = [name for name in unique if name not in ids]
        for start in range(0, len(missing), BATCH_SIZE):
            ids.update(await self._query(missing[start : start + BATCH_SIZE]))
        return {name: _records(name, found) for name, found in ids.items() if found}

    def _from_cache(self, names: Sequence[PackageName]) -> dict[PackageName, tuple[str, ...]]:
        cached = ((name, self._cached(name)) for name in names)
        return {name: ids for name, ids in cached if ids is not None}

    def _cached(self, name: PackageName) -> tuple[str, ...] | None:
        entry = self._cache.get(NAMESPACE, str(name))
        if entry is None or not entry.is_fresh(self._clock.now()):
            return None
        return tuple(json.loads(entry.payload))

    async def _query(self, chunk: Sequence[PackageName]) -> dict[PackageName, tuple[str, ...]]:
        queries = [
            {"package": {"name": n.value, "ecosystem": self._osv[n.ecosystem]}} for n in chunk
        ]
        reply = await self._fetcher.post_json(self._url, {"queries": queries})
        if reply.status != 200:  # noqa: PLR2004 - HTTP OK
            msg = f"OSV querybatch answered HTTP {reply.status}"
            raise SourceUnavailableError(msg)
        batch = _Batch.model_validate(reply.json())
        if len(batch.results) != len(chunk):
            msg = "OSV querybatch returned a different number of results"
            raise SourceUnavailableError(msg)
        found = {
            name: tuple(v.id for v in result.vulns if v.id.startswith(MALICIOUS_PREFIX))
            for name, result in zip(chunk, batch.results, strict=True)
        }
        self._remember(found)
        return found

    def _remember(self, found: Mapping[PackageName, tuple[str, ...]]) -> None:
        now = self._clock.now()
        for name, ids in found.items():
            payload = json.dumps(list(ids))
            self._cache.put(
                CachedEntry(
                    NAMESPACE,
                    str(name),
                    found=True,
                    payload=payload,
                    etag=None,
                    fetched_at=now,
                    expires_at=now + self._ttl,
                )
            )
