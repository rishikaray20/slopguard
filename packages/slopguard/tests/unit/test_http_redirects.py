"""Per-source redirect allow-lists (ADR 0011), shaped like a GitHub release download.

Hop shapes follow docs/verification/github-release-downloads.md (GR1, GR6): a tagged download
answers 302 from github.com to release-assets.githubusercontent.com with a signed query.
"""

import logging
import random

import httpx
import pytest
import respx
from sg_support import SETTINGS

from slopguard.adapters.http.fetcher import (
    HttpFetcher,
    RedirectPolicy,
    build_client,
    protect_signed_urls,
    safe_url,
)
from slopguard.ports.registry import SourceUnavailableError

ASSETS = "release-assets.githubusercontent.com"
START = "https://github.com/o/r/releases/download/v1/metrics.json"
BLOB = f"https://{ASSETS}/github-production-release-asset/1/0f-uuid"
SIGNED = "sig=zz-not-a-signature&jwt=zz-not-a-jwt&se=2026-12-17T04%3A33%3A00Z"
GITHUB = RedirectPolicy(frozenset({ASSETS}))


async def _no_sleep(_: float) -> None:
    return None


@pytest.fixture
async def github(http_client: httpx.AsyncClient) -> HttpFetcher:
    return HttpFetcher(
        http_client, SETTINGS, sleep=_no_sleep, rng=random.Random(0), redirects=GITHUB
    )


def _redirect(source: str, location: str) -> respx.Route:
    return respx.get(source).respond(302, headers={"Location": location})


@respx.mock
async def test_an_allowed_cross_host_hop_drops_credentials(github: HttpFetcher) -> None:
    first = _redirect(START, f"{BLOB}?{SIGNED}")
    blob = respx.get(BLOB).respond(200, content=b"data")
    secret = {"Authorization": "Bearer zz-not-a-token", "Cookie": "a=b", "X-Api-Key": "k"}
    reply = await github.get(START, headers={**secret, "Accept": "*/*"})
    assert (reply.status, reply.body) == (200, b"data")
    assert first.calls.last.request.headers["Authorization"] == secret["Authorization"]
    sent = blob.calls.last.request
    assert sent.url.params["sig"] == "zz-not-a-signature"
    for name in ("Authorization", "Cookie", "X-Api-Key"):
        assert name not in sent.headers
    assert sent.headers["Accept"] == "*/*"
    assert sent.headers["User-Agent"] == SETTINGS.user_agent


@respx.mock
async def test_the_latest_link_needs_one_same_host_hop_first(github: HttpFetcher) -> None:
    latest = "https://github.com/o/r/releases/latest/download/metrics.json"
    _redirect(latest, START)
    _redirect(START, f"{BLOB}?{SIGNED}")
    respx.get(BLOB).respond(200, content=b"data")
    assert (await github.get(latest)).body == b"data"


@pytest.mark.parametrize(
    "target",
    [
        "https://objects.githubusercontent.com/github-production-release-asset/1/x",
        "https://github-releases.githubusercontent.com/1/x",
        f"https://evil.{ASSETS}/x",
        f"https://{ASSETS}.evil.example/x",
        f"https://{ASSETS}:8443/x",
        "https://raw.githubusercontent.com/o/r/main/metrics.json",
    ],
)
@respx.mock
async def test_any_other_host_is_refused(github: HttpFetcher, target: str) -> None:
    _redirect(START, f"{target}?{SIGNED}")
    with pytest.raises(SourceUnavailableError, match="another host") as caught:
        await github.get(START)
    assert "zz-not" not in str(caught.value)


@pytest.mark.parametrize(
    "target", [f"http://{ASSETS}/github-production-release-asset/1/x", "http://github.com/o/r"]
)
@respx.mock
async def test_a_downgrade_to_http_is_refused(github: HttpFetcher, target: str) -> None:
    _redirect(START, f"{target}?{SIGNED}")
    with pytest.raises(SourceUnavailableError, match="non-https") as caught:
        await github.get(START)
    assert "zz-not" not in str(caught.value)


@respx.mock
async def test_an_allowed_host_cannot_send_the_client_onwards(github: HttpFetcher) -> None:
    _redirect(START, f"{BLOB}?{SIGNED}")
    _redirect(BLOB, "https://github.com/o/r/elsewhere")
    with pytest.raises(SourceUnavailableError, match="another host"):
        await github.get(START)


@respx.mock
async def test_the_hop_limit_is_per_policy(http_client: httpx.AsyncClient) -> None:
    one_hop = HttpFetcher(http_client, SETTINGS, redirects=RedirectPolicy(frozenset({ASSETS}), 1))
    latest = "https://github.com/o/r/releases/latest/download/metrics.json"
    _redirect(latest, START)
    _redirect(START, f"{BLOB}?{SIGNED}")
    respx.get(BLOB).respond(200, content=b"data")
    assert (await one_hop.get(START)).body == b"data"
    with pytest.raises(SourceUnavailableError, match="too many"):
        await one_hop.get(latest)


@respx.mock
async def test_the_default_policy_still_refuses_every_other_host(
    http_client: httpx.AsyncClient,
) -> None:
    plain = HttpFetcher(http_client, SETTINGS)
    _redirect(START, f"{BLOB}?{SIGNED}")
    with pytest.raises(SourceUnavailableError, match="another host"):
        await plain.get(START)


@respx.mock
async def test_a_retry_starts_again_from_the_original_url(github: HttpFetcher) -> None:
    first = _redirect(START, f"{BLOB}?{SIGNED}")
    respx.get(BLOB).mock(side_effect=[httpx.Response(503), httpx.Response(200, content=b"ok")])
    assert (await github.get(START)).body == b"ok"
    assert first.call_count == 2  # the signed URL is never reused


@respx.mock
async def test_signed_queries_are_never_logged(
    github: HttpFetcher, caplog: pytest.LogCaptureFixture
) -> None:
    logging.getLogger("httpx").setLevel(logging.NOTSET)  # as an application would leave it
    protect_signed_urls()
    _redirect(START, f"{BLOB}?{SIGNED}")
    respx.get(BLOB).respond(200, content=b"data")
    with caplog.at_level(logging.DEBUG):
        await github.get(START)
    assert any(getattr(r, "to", "") == BLOB for r in caplog.records)
    assert "zz-not" not in caplog.text + "".join(str(vars(r)) for r in caplog.records)
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING


@respx.mock
async def test_the_client_stores_no_cookies() -> None:
    client = build_client(SETTINGS)
    try:
        respx.get(START).respond(200, headers={"Set-Cookie": "_gh_sess=zz; Path=/; Secure"})
        second = respx.get("https://github.com/next").respond(200)
        await client.get(START)
        await client.get("https://github.com/next")
        assert "cookie" not in second.calls.last.request.headers
        assert not client.cookies
    finally:
        await client.aclose()


def test_a_malformed_target_is_refused() -> None:
    with pytest.raises(SourceUnavailableError, match="malformed"):
        GITHUB.crosses(START, f"https://{ASSETS}:notaport/x?{SIGNED}")


def test_safe_url_keeps_scheme_host_and_path_only() -> None:
    assert safe_url(f"https://u:p@{ASSETS}:443/a/b?{SIGNED}#f") == f"https://{ASSETS}/a/b"
