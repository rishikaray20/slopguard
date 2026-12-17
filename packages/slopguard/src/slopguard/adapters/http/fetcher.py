"""Shared, polite HTTP access for every registry and feed adapter (section 2.5 and 2.7).

* TLS verification always on; explicit timeouts; HTTP/2 with pooling (one shared client).
* Response bodies are streamed and capped; oversized replies are rejected.
* Redirects are followed only to the same scheme and host, at most a few hops, unless the
  caller injects a ``RedirectPolicy`` naming the exact extra hosts one source may redirect to
  (https only, port 443). Crossing hosts drops every request header except a few harmless
  ones, so no credential travels on; the client never stores cookies (ADR 0011).
* Only scheme, host and path of a URL are ever logged or put in an error: a redirect target
  can carry a signed query string that grants access to an object.
* 429/5xx and transport errors are retried with full-jitter exponential backoff, honouring
  ``Retry-After``. A per-host minimum interval keeps request rates polite.
* Identical concurrent GETs are de-duplicated; conditional requests use ETag / Last-Modified.
"""

import asyncio
import json
import logging
import random
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from http.cookiejar import CookieJar, DefaultCookiePolicy
from time import monotonic
from urllib.parse import urljoin, urlsplit

import httpx

from slopguard.ports.registry import SourceUnavailableError

LOG = logging.getLogger(__name__)
LOG.addHandler(logging.NullHandler())  # library: the application decides what is shown
RETRYABLE = frozenset({429, 500, 502, 503, 504})
REDIRECTS = frozenset({301, 302, 303, 307, 308})
MAX_REDIRECTS = 3
# Request headers that may follow a redirect to another host; everything else (Authorization,
# Cookie, API keys, conditional headers) is dropped there.
CROSS_HOST_HEADERS = frozenset({"accept", "accept-encoding", "user-agent"})
# Transport libraries that log full request URLs or header blocks at INFO/DEBUG level.
TRANSPORT_LOGGERS = ("httpx", "httpcore", "h2", "hpack")

type Sleeper = Callable[[float], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class HttpSettings:
    user_agent: str
    timeout_seconds: float = 15.0  # per phase (connect, each read, write, pool)
    # Wall-clock cap on one send plus reading its body, so a slow trickle ends too. Waiting for
    # a concurrency slot or the per-host pacer is not counted; each redirect hop and each retry
    # gets its own cap (at most (MAX_REDIRECTS + 1) * (max_retries + 1) caps per request).
    total_seconds: float = 120.0
    max_bytes: int = 64 * 1024 * 1024
    max_retries: int = 4
    backoff_base: float = 0.5
    backoff_cap: float = 30.0
    concurrency: int = 8
    min_interval_seconds: float = 0.05  # per host; <= 20 req/s


@dataclass(frozen=True, slots=True)
class HttpReply:
    status: int
    body: bytes
    etag: str | None = None
    last_modified: str | None = None

    def json(self) -> object:
        return json.loads(self.body)


@dataclass(frozen=True, slots=True)
class Conditional:
    etag: str | None = None
    last_modified: str | None = None

    def headers(self) -> dict[str, str]:
        out = {"If-None-Match": self.etag} if self.etag else {}
        if self.last_modified:
            out["If-Modified-Since"] = self.last_modified
        return out


class ResponseTooLargeError(SourceUnavailableError):
    pass


def _no_cookies() -> CookieJar:
    """Return a jar that accepts no cookie, so no hop can plant one for later requests."""
    return CookieJar(DefaultCookiePolicy(allowed_domains=[]))


def _refuse(request: httpx.Request) -> httpx.Response:
    msg = "offline mode: no network requests are made"
    raise httpx.ConnectError(msg, request=request)


def build_client(settings: HttpSettings, *, offline: bool = False) -> httpx.AsyncClient:
    """Return the one shared client: verified TLS, HTTP/2, no automatic redirects.

    ``trust_env=False``: proxy variables, ``SSL_CERT_FILE`` and netrc credentials from the
    environment are ignored, so the trust store and request path cannot be changed from
    outside (section 2 rule 7). Cookies are never stored. ``offline`` swaps the transport
    for one that refuses every request, so only cached answers are used and anything else
    becomes "unavailable".
    """
    transport = httpx.MockTransport(_refuse) if offline else None
    return httpx.AsyncClient(
        transport=transport,
        http2=True,
        verify=True,
        trust_env=False,
        follow_redirects=False,
        cookies=_no_cookies(),
        timeout=httpx.Timeout(settings.timeout_seconds),
        limits=httpx.Limits(max_connections=settings.concurrency * 2),
        headers={"User-Agent": settings.user_agent, "Accept-Encoding": "gzip"},
    )


def retry_after_seconds(value: str | None, now_epoch: float) -> float | None:
    """Parse ``Retry-After`` as delta-seconds or an HTTP date."""
    if not value:
        return None
    if value.strip().isdigit():
        return float(value.strip())
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - now_epoch)
    except (TypeError, ValueError, IndexError):
        return None


def check_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        msg = "only credential-free https URLs are allowed"
        raise SourceUnavailableError(msg)


@dataclass
class _HostPacer:
    interval: float
    _next: dict[str, float] = field(default_factory=dict)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def wait(self, host: str, sleep: Sleeper) -> None:
        async with self._lock:
            now = monotonic()
            slot = max(now, self._next.get(host, now))
            self._next[host] = slot + self.interval
        if slot > now:
            await sleep(slot - now)


def safe_url(url: str) -> str:
    """Scheme, host and path only: never the query (it may be a signature) or user info."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.hostname or ''}{parts.path}"


def protect_signed_urls() -> None:
    """Keep transport libraries from logging full URLs and header blocks (signed queries).

    Called by a composition root whose source redirects to signed URLs. Warnings still show.
    """
    for name in TRANSPORT_LOGGERS:
        logger = logging.getLogger(name)
        logger.setLevel(max(logger.getEffectiveLevel(), logging.WARNING))


def _origin(url: str) -> tuple[str, str | None, int | None]:
    parts = urlsplit(url)
    return parts.scheme, parts.hostname, parts.port


@dataclass(frozen=True, slots=True)
class RedirectPolicy:
    """Where a redirect may lead. The default allows the same scheme, host and port only.

    ``allowed_hosts`` lists the exact (lower-case) hosts one source may also redirect to, over
    https on port 443. There are no wildcards. Every hop must be https: no downgrade.
    """

    allowed_hosts: frozenset[str] = frozenset()
    max_redirects: int = MAX_REDIRECTS

    def crosses(self, current: str, target: str) -> bool:
        """Return whether the hop leaves the current origin; raise if it is not allowed."""
        source = urlsplit(current).hostname
        try:
            scheme, host, port = _origin(target)
        except ValueError:  # an unparsable port
            msg = f"refused redirect from {source} to a malformed URL"
            raise SourceUnavailableError(msg) from None
        if scheme != "https":
            msg = f"refused redirect from {source} to a non-https URL"
            raise SourceUnavailableError(msg)
        if (scheme, host, port) == _origin(current):
            return False
        if host in self.allowed_hosts and port in {None, 443}:
            return True
        msg = f"refused redirect from {source} to another host ({str(host)[:80]})"
        raise SourceUnavailableError(msg)


SAME_ORIGIN_ONLY = RedirectPolicy()


def _cross_host(headers: Mapping[str, str]) -> dict[str, str]:
    return {k: v for k, v in headers.items() if k.lower() in CROSS_HOST_HEADERS}


@dataclass(frozen=True, slots=True)
class _Outcome:
    reply: HttpReply | None
    retry_after: float | None = None


class LazyClient:
    """Builds the shared client on first use, so a fully cached run never loads the CA bundle."""

    def __init__(self, settings: HttpSettings, *, offline: bool = False) -> None:
        self._settings = settings
        self._offline = offline
        self._client: httpx.AsyncClient | None = None

    def get(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = build_client(self._settings, offline=self._offline)
        return self._client

    def is_started(self) -> bool:
        return self._client is not None

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


class HttpFetcher:
    """Polite GET/POST with retries, pacing, caps and in-flight de-duplication."""

    def __init__(
        self,
        client: httpx.AsyncClient | LazyClient,
        settings: HttpSettings,
        sleep: Sleeper = asyncio.sleep,
        rng: random.Random | None = None,
        wall_clock: Callable[[], float] | None = None,
        redirects: RedirectPolicy = SAME_ORIGIN_ONLY,
    ) -> None:
        self._client = client
        self._redirects = redirects
        self._settings = settings
        self._sleep = sleep
        self._rng = rng or random.Random()  # noqa: S311 - jitter, not cryptography
        self._wall_clock = wall_clock or time.time
        self._gate = asyncio.Semaphore(settings.concurrency)
        self._pacer = _HostPacer(settings.min_interval_seconds)
        self._inflight: dict[tuple[str, tuple[tuple[str, str], ...]], asyncio.Task[HttpReply]] = {}

    async def get(
        self,
        url: str,
        headers: Mapping[str, str] | None = None,
        conditional: Conditional | None = None,
    ) -> HttpReply:
        merged = {**(headers or {}), **(conditional.headers() if conditional else {})}
        key = (url, tuple(sorted(merged.items())))
        task = self._inflight.get(key)
        if task is None:
            task = asyncio.ensure_future(self._with_retries("GET", url, merged, None))
            self._inflight[key] = task
            task.add_done_callback(lambda _: self._inflight.pop(key, None))
        return await asyncio.shield(task)

    async def post_json(self, url: str, payload: Mapping[str, object]) -> HttpReply:
        body = json.dumps(payload, separators=(",", ":")).encode()
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        return await self._with_retries("POST", url, headers, body)

    async def _with_retries(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> HttpReply:
        for attempt in range(self._settings.max_retries + 1):
            outcome = await self._attempt(method, url, headers, body)
            if outcome.reply is not None:
                return outcome.reply
            if attempt < self._settings.max_retries:
                await self._sleep(self._delay(attempt, outcome.retry_after))
        msg = f"{method} {urlsplit(url).hostname} failed after {self._settings.max_retries} retries"
        raise SourceUnavailableError(msg)

    def _delay(self, attempt: int, retry_after: float | None) -> float:
        jitter = self._rng.uniform(
            0, min(self._settings.backoff_cap, self._settings.backoff_base * 2**attempt)
        )
        if retry_after is None:
            return jitter
        if retry_after > self._settings.backoff_cap * 4:
            msg = f"server asked to wait {retry_after:.0f}s; giving up politely"
            raise SourceUnavailableError(msg)
        return max(retry_after, jitter)

    async def _attempt(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> _Outcome:
        try:
            reply, retry_after = await self._send_following(method, url, headers, body)
        except (httpx.TransportError, TimeoutError) as exc:
            LOG.warning(
                "transport error",
                extra={"host": urlsplit(url).hostname, "error": type(exc).__name__},
            )
            return _Outcome(None)
        if reply.status in RETRYABLE:
            LOG.warning(
                "retryable status", extra={"host": urlsplit(url).hostname, "status": reply.status}
            )
            return _Outcome(None, retry_after)
        return _Outcome(reply)

    async def _send_following(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> tuple[HttpReply, float | None]:
        # Every attempt starts again from ``url``: a signed redirect target is never reused.
        current, sent = url, headers
        for _ in range(self._redirects.max_redirects + 1):
            check_url(current)
            reply, location, retry_after = await self._send_once(method, current, sent, body)
            if location is None:
                return reply, retry_after
            target = urljoin(current, location)
            if self._redirects.crosses(current, target):
                sent = _cross_host(sent)
            LOG.debug("redirect", extra={"to": safe_url(target)})
            current = target
        msg = "too many redirects"
        raise SourceUnavailableError(msg)

    async def _send_once(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> tuple[HttpReply, str | None, float | None]:
        async with self._gate:
            await self._pacer.wait(urlsplit(url).hostname or "", self._sleep)
            client = self._client.get() if isinstance(self._client, LazyClient) else self._client
            request = client.build_request(method, url, headers=dict(headers), content=body)
            async with asyncio.timeout(self._settings.total_seconds):
                response = await client.send(request, stream=True)
                try:
                    return await self._read(response)
                finally:
                    await response.aclose()

    async def _read(self, response: httpx.Response) -> tuple[HttpReply, str | None, float | None]:
        status = response.status_code
        LOG.debug("http reply", extra={"host": response.url.host, "status": status})
        retry_after = retry_after_seconds(response.headers.get("retry-after"), self._wall_clock())
        if status in REDIRECTS:
            return HttpReply(status, b""), response.headers.get("location"), None
        body = await self._read_capped(response)
        etag, modified = response.headers.get("etag"), response.headers.get("last-modified")
        return HttpReply(status, body, etag, modified), None, retry_after

    async def _read_capped(self, response: httpx.Response) -> bytes:
        limit = self._settings.max_bytes
        declared = response.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            msg = f"response declares {declared} bytes (cap {limit})"
            raise ResponseTooLargeError(msg)
        chunks: list[bytes] = []
        total = 0
        async for chunk in response.aiter_bytes():
            total += len(chunk)
            if total > limit:
                msg = f"response exceeded {limit} bytes"
                raise ResponseTooLargeError(msg)
            chunks.append(chunk)
        return b"".join(chunks)
