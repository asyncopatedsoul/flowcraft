"""A polite HTTP client: robots.txt, per-host rate limiting, retries, optional cache.

Standard library only, so the tool runs anywhere with Python 3.10+ and no install step.
`urllib` honours the HTTPS_PROXY / HTTP_PROXY environment variables by default, which
matters in sandboxed environments that route egress through a proxy.
"""

from __future__ import annotations

import email.utils
import gzip
import hashlib
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import zlib
from dataclasses import dataclass
from typing import Optional

log = logging.getLogger("media_gatherer.fetch")

DEFAULT_USER_AGENT = (
    "flowcraft-media-gatherer/0.1 (+https://github.com/asyncopatedsoul/flowcraft) "
    "python-urllib"
)

RETRY_STATUS = {408, 429, 500, 502, 503, 504}


class FetchError(Exception):
    """Raised when a request cannot be completed after retries."""

    def __init__(self, url: str, message: str, status: Optional[int] = None):
        super().__init__(f"{url}: {message}")
        self.url = url
        self.status = status


@dataclass
class Response:
    url: str  # final URL after redirects
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def content_type(self) -> Optional[str]:
        ct = self.headers.get("content-type")
        return ct.split(";")[0].strip().lower() if ct else None

    def text(self, fallback: str = "utf-8") -> str:
        charset = fallback
        ct = self.headers.get("content-type", "")
        if "charset=" in ct:
            charset = ct.split("charset=")[-1].split(";")[0].strip().strip('"')
        try:
            return self.body.decode(charset, errors="replace")
        except LookupError:
            return self.body.decode(fallback, errors="replace")


class Fetcher:
    """Rate-limited, retrying HTTP GET with robots.txt enforcement.

    Args:
        user_agent: sent on every request and used for the robots.txt lookup.
        delay: minimum seconds between requests to the same host.
        timeout: per-request socket timeout.
        retries: attempts after the first for retryable statuses / transport errors.
        respect_robots: when False, robots.txt is not consulted. Off-switch exists for
            content you own or have permission to fetch; it defaults to on.
        cache_dir: when set, successful GET bodies are cached on disk so reruns and
            resumes do not re-hit the origin.
    """

    def __init__(
        self,
        user_agent: str = DEFAULT_USER_AGENT,
        delay: float = 1.0,
        timeout: float = 30.0,
        retries: int = 3,
        respect_robots: bool = True,
        cache_dir: Optional[str] = None,
        max_bytes: int = 64 * 1024 * 1024,
    ):
        self.user_agent = user_agent
        self.delay = delay
        self.timeout = timeout
        self.retries = retries
        self.respect_robots = respect_robots
        self.cache_dir = cache_dir
        self.max_bytes = max_bytes
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, Optional[urllib.robotparser.RobotFileParser]] = {}
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler(),  # reads *_PROXY env vars
            urllib.request.HTTPRedirectHandler(),
        )
        if cache_dir:
            os.makedirs(cache_dir, exist_ok=True)

    # ------------------------------------------------------------------ politeness

    def _host(self, url: str) -> str:
        return urllib.parse.urlsplit(url).netloc.lower()

    def _sleep_for_host(self, host: str) -> None:
        last = self._last_request.get(host)
        if last is not None:
            wait = self.delay - (time.monotonic() - last)
            if wait > 0:
                time.sleep(wait)
        self._last_request[host] = time.monotonic()

    def allowed(self, url: str) -> bool:
        """True when robots.txt permits this user agent to fetch `url`."""
        if not self.respect_robots:
            return True
        parts = urllib.parse.urlsplit(url)
        host = parts.netloc.lower()
        if host not in self._robots:
            self._robots[host] = self._load_robots(f"{parts.scheme}://{parts.netloc}")
        rp = self._robots[host]
        if rp is None:  # no robots.txt, or it could not be read -> allowed
            return True
        return rp.can_fetch(self.user_agent, url)

    def _load_robots(self, origin: str) -> Optional[urllib.robotparser.RobotFileParser]:
        url = f"{origin}/robots.txt"
        try:
            resp = self._raw_get(url, accept="text/plain")
        except Exception as exc:  # noqa: BLE001 - robots is best-effort
            log.debug("robots.txt unavailable for %s (%s); allowing", origin, exc)
            return None
        if resp.status != 200 or not resp.body:
            return None
        rp = urllib.robotparser.RobotFileParser()
        rp.parse(resp.text().splitlines())
        return rp

    # ------------------------------------------------------------------- fetching

    def get(self, url: str, accept: Optional[str] = None, use_cache: bool = True) -> Response:
        """GET `url`, honouring robots, rate limit, retries and the disk cache."""
        if not self.allowed(url):
            raise FetchError(url, "blocked by robots.txt")

        cache_path = self._cache_path(url) if (self.cache_dir and use_cache) else None
        if cache_path and os.path.exists(cache_path):
            with open(cache_path, "rb") as fh:
                body = fh.read()
            log.debug("cache hit %s", url)
            return Response(url=url, status=200, headers={"x-cache": "hit"}, body=body)

        last_error: Optional[Exception] = None
        for attempt in range(self.retries + 1):
            self._sleep_for_host(self._host(url))
            try:
                resp = self._raw_get(url, accept=accept)
            except urllib.error.HTTPError as exc:
                body = b""
                try:
                    body = exc.read()
                except Exception:  # noqa: BLE001
                    pass
                if exc.code in RETRY_STATUS and attempt < self.retries:
                    self._backoff(attempt, exc.headers.get("Retry-After") if exc.headers else None)
                    last_error = exc
                    continue
                raise FetchError(url, f"HTTP {exc.code} {exc.reason}", status=exc.code) from exc
            except Exception as exc:  # noqa: BLE001 - transport errors are retryable
                if attempt < self.retries:
                    self._backoff(attempt, None)
                    last_error = exc
                    continue
                raise FetchError(url, str(exc)) from exc

            if cache_path:
                tmp = cache_path + ".part"
                with open(tmp, "wb") as fh:
                    fh.write(resp.body)
                os.replace(tmp, cache_path)
            return resp

        raise FetchError(url, f"exhausted retries: {last_error}")

    def _backoff(self, attempt: int, retry_after: Optional[str]) -> None:
        wait = 2.0**attempt
        if retry_after:
            try:
                wait = max(wait, float(retry_after))
            except ValueError:
                parsed = email.utils.parsedate_to_datetime(retry_after)
                if parsed:
                    wait = max(wait, (parsed.timestamp() - time.time()))
        wait = max(0.0, min(wait, 60.0))
        log.debug("retrying in %.1fs", wait)
        time.sleep(wait)

    def _raw_get(self, url: str, accept: Optional[str] = None) -> Response:
        req = urllib.request.Request(url, method="GET")
        req.add_header("User-Agent", self.user_agent)
        req.add_header("Accept-Encoding", "gzip, deflate")
        req.add_header("Accept", accept or "*/*")
        with self._opener.open(req, timeout=self.timeout) as raw:
            body = raw.read(self.max_bytes + 1)
            if len(body) > self.max_bytes:
                raise FetchError(url, f"response exceeds max_bytes ({self.max_bytes})")
            headers = {k.lower(): v for k, v in raw.headers.items()}
            body = _decompress(body, headers.get("content-encoding"))
            return Response(url=raw.geturl(), status=raw.status, headers=headers, body=body)

    def _cache_path(self, url: str) -> str:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        assert self.cache_dir is not None
        return os.path.join(self.cache_dir, digest)


def _decompress(body: bytes, encoding: Optional[str]) -> bytes:
    if not encoding:
        return body
    encoding = encoding.lower()
    try:
        if encoding == "gzip":
            return gzip.decompress(body)
        if encoding == "deflate":
            return zlib.decompress(body, -zlib.MAX_WBITS)
    except Exception:  # noqa: BLE001 - some servers mislabel; fall back to raw
        return body
    return body
