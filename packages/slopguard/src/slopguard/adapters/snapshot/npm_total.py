"""npm's own document count: the estimated denominator of the npm snapshot's coverage share.

docs/verification/npm-listing.md (NL1, NL2, NL15): ``GET https://replicate.npmjs.com/registry/``
returns ``{db_name, engine, doc_count, update_seq}`` and is not edge-cached, unlike the root
``/``, which is cached for 4 h and was seen lagging. ``doc_count`` equals ``_all_docs``
``total_rows`` read at the same moment, but whether it counts deleted or unpublished packages
is UNVERIFIED (NL17), so the share it gives is labelled "estimated". ``update_seq`` is opaque
(NL24): it is recorded as text and never compared. The registry root
``https://registry.npmjs.org/`` returns ``{}`` and cannot give a count (NL14).
"""

from slopguard.adapters.http.fetcher import HttpFetcher
from slopguard.adapters.http.history_codec import EdgeModel
from slopguard.domain.registry import RegistryTotal
from slopguard.ports.registry import SourceUnavailableError

REPLICATE_DB_URL = "https://replicate.npmjs.com/registry/"


class _ReplicateDatabase(EdgeModel):
    doc_count: int
    update_seq: int | str


async def fetch_npm_total(fetcher: HttpFetcher, url: str = REPLICATE_DB_URL) -> RegistryTotal:
    """Read npm's document count in one request (sequential; the fetcher backs off on 429)."""
    reply = await fetcher.get(url)
    if reply.status != 200:  # noqa: PLR2004 - HTTP OK
        msg = f"npm replicate answered HTTP {reply.status}"
        raise SourceUnavailableError(msg)
    try:
        database = _ReplicateDatabase.model_validate(reply.json())
    except ValueError as exc:  # bad JSON, bad UTF-8 or a pydantic ValidationError
        msg = "npm replicate answered with an unexpected body"
        raise SourceUnavailableError(msg) from exc
    if database.doc_count <= 0:
        msg = "npm replicate reported no documents"
        raise SourceUnavailableError(msg)
    basis = f"npm replicate /registry/ doc_count (update_seq {database.update_seq})"
    return RegistryTotal(database.doc_count, basis)
