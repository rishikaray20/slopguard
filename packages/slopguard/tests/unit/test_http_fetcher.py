import asyncio
import random

import httpx
import pytest
import respx
from sg_support import SETTINGS

from slopguard.adapters.http.fetcher import (
    Conditional,
    HttpFetcher,
    HttpSettings,
    LazyClient,
    ResponseTooLargeError,
    check_url,
    retry_after_seconds,
)
from slopguard.ports.registry import SourceUnavailableError

URL = "https://registry.example/pkg"


@respx.mock
async def test_get_returns_body_and_etag(fetcher: HttpFetcher) -> None:
    respx.get(URL).respond(200, json={"ok": True}, headers={"ETag": '"abc"'})
    reply = await fetcher.get(URL)
    assert reply.json() == {"ok": True}
    assert reply.etag == '"abc"'


@respx.mock
async def test_sends_user_agent_and_conditional_headers(fetcher: HttpFetcher) -> None:
    route = respx.get(URL).respond(304)
    reply = await fetcher.get(URL, conditional=Conditional('"e"', "Wed, 01 Jan 2025 00:00:00 GMT"))
    sent = route.calls.last.request
    assert reply.status == 304
    assert sent.headers["If-None-Match"] == '"e"'
    assert sent.headers["If-Modified-Since"].startswith("Wed")
    assert sent.headers["User-Agent"] == "slopguard-tests/0"


@respx.mock
async def test_retries_retryable_statuses_then_succeeds(fetcher: HttpFetcher) -> None:
    route = respx.get(URL).mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(429, headers={"Retry-After": "1"}),
            httpx.Response(200, json=[]),
        ]
    )
    assert (await fetcher.get(URL)).status == 200
    assert route.call_count == 3


@respx.mock
async def test_gives_up_after_retries(fetcher: HttpFetcher) -> None:
    respx.get(URL).mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(SourceUnavailableError):
        await fetcher.get(URL)


@respx.mock
async def test_refuses_excessive_retry_after(fetcher: HttpFetcher) -> None:
    respx.get(URL).respond(429, headers={"Retry-After": "86400"})
    with pytest.raises(SourceUnavailableError, match="giving up"):
        await fetcher.get(URL)


@respx.mock
async def test_follows_same_host_redirects_only(fetcher: HttpFetcher) -> None:
    respx.get(URL).respond(301, headers={"Location": "/other"})
    respx.get("https://registry.example/other").respond(200, json=1)
    assert (await fetcher.get(URL)).json() == 1
    respx.get("https://registry.example/away").respond(
        302, headers={"Location": "https://evil.example/"}
    )
    with pytest.raises(SourceUnavailableError, match="another host"):
        await fetcher.get("https://registry.example/away")


@respx.mock
async def test_redirect_loops_are_bounded(fetcher: HttpFetcher) -> None:
    respx.get(URL).respond(302, headers={"Location": URL})
    with pytest.raises(SourceUnavailableError, match="too many"):
        await fetcher.get(URL)


@respx.mock
async def test_response_size_is_capped(http_client: httpx.AsyncClient) -> None:
    small = HttpFetcher(http_client, HttpSettings("ua", max_bytes=10, min_interval_seconds=0))
    respx.get(URL).respond(200, content=b"x" * 50)
    with pytest.raises(ResponseTooLargeError):
        await small.get(URL)
    respx.get("https://registry.example/declared").respond(
        200, content=b"x" * 50, headers={"Content-Length": "50"}
    )
    with pytest.raises(ResponseTooLargeError):
        await small.get("https://registry.example/declared")


@respx.mock
async def test_concurrent_identical_gets_are_deduplicated(fetcher: HttpFetcher) -> None:
    route = respx.get(URL).respond(200, json=1)
    replies = await asyncio.gather(*(fetcher.get(URL) for _ in range(5)))
    assert {r.status for r in replies} == {200}
    assert route.call_count == 1


@respx.mock
async def test_post_json(fetcher: HttpFetcher) -> None:
    route = respx.post(URL).respond(200, json={"results": []})
    await fetcher.post_json(URL, {"queries": []})
    assert route.calls.last.request.content == b'{"queries":[]}'


@pytest.mark.parametrize(
    "url",
    [
        "http://registry.example/x",
        "https://user:pw@registry.example/x",  # pragma: allowlist secret
        "file:///etc/passwd",
    ],
)
def test_only_credential_free_https_is_allowed(url: str) -> None:
    with pytest.raises(SourceUnavailableError):
        check_url(url)


def test_retry_after_parsing() -> None:
    assert retry_after_seconds("5", 0) == 5
    assert retry_after_seconds(None, 0) is None
    assert retry_after_seconds("garbage", 0) is None
    assert retry_after_seconds("Thu, 01 Jan 1970 00:00:10 GMT", 4) == pytest.approx(6)


async def test_pacer_spaces_requests_per_host(http_client: httpx.AsyncClient) -> None:
    waits: list[float] = []

    async def record(seconds: float) -> None:
        waits.append(seconds)

    paced = HttpFetcher(
        http_client, HttpSettings("ua", min_interval_seconds=10), sleep=record, rng=random.Random(1)
    )
    with respx.mock:
        respx.get(URL).respond(200, json=1)
        await paced.get(URL)
        await paced.get(URL, headers={"X": "1"})
    assert waits
    assert max(waits) > 5


async def test_lazy_client_opens_only_when_a_request_is_made() -> None:
    lazy = LazyClient(SETTINGS)
    assert not lazy.is_started()
    await lazy.aclose()  # closing an unopened client is a no-op
    with respx.mock:
        respx.get(URL).respond(200, json={})
        fetcher = HttpFetcher(lazy, SETTINGS)
        await fetcher.get(URL)
    assert lazy.is_started()
    await lazy.aclose()
    assert not lazy.is_started()


@respx.mock
async def test_a_slow_server_hits_the_total_deadline(http_client: httpx.AsyncClient) -> None:
    async def trickle(_request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200)

    respx.get(URL).mock(side_effect=trickle)
    settings = HttpSettings("slopguard-tests/0", total_seconds=0.05, max_retries=0)
    slow = HttpFetcher(http_client, settings, rng=random.Random(0))
    with pytest.raises(SourceUnavailableError, match="failed after 0 retries"):
        await slow.get(URL)


def test_the_environment_cannot_change_trust_or_routing() -> None:
    from slopguard.adapters.http.fetcher import build_client  # noqa: PLC0415

    client = build_client(HttpSettings("slopguard-tests/0"))
    assert client.trust_env is False
