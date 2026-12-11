from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

USER_AGENT = "ArticleGap/0.1.0 (https://github.com/ahmershahdev/articlegap)"
MAX_RETRY_DELAY = 60
RETRYABLE_HTTP_STATUSES = {408, 429, 500, 502, 503, 504}


@dataclass(frozen=True)
class HTTPResponse:
    status: int
    body: bytes = b""
    retry_after: str | None = None


type HTTPTransport = Callable[[Request, float], HTTPResponse]


@dataclass
class _RequestCount:
    minimum_interval: float
    by_host: Counter[str] = field(default_factory=Counter)
    next_start: float = 0

    def record(self, request: Request) -> None:
        wait = self.next_start - monotonic()
        if wait > 0:
            sleep(wait)
        self.next_start = monotonic() + self.minimum_interval
        self.by_host[urlsplit(request.full_url).hostname or "unknown"] += 1


_active_count: ContextVar[_RequestCount | None] = ContextVar(
    "active_request_count", default=None
)


@contextmanager
def count_requests(*, minimum_interval: float = 0) -> Iterator[Counter[str]]:
    count = _RequestCount(minimum_interval)
    token = _active_count.set(count)
    try:
        yield count.by_host
    finally:
        _active_count.reset(token)


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


def send(
    request: Request, timeout: float, *, follow_redirects: bool = True
) -> HTTPResponse:
    if (count := _active_count.get()) is not None:
        count.record(request)
    open_request = urlopen if follow_redirects else build_opener(_NoRedirects()).open
    try:
        with open_request(request, timeout=timeout) as response:
            return HTTPResponse(
                response.status, response.read(), response.headers.get("Retry-After")
            )
    except HTTPError as error:
        with error:
            return HTTPResponse(
                error.code, retry_after=error.headers.get("Retry-After")
            )


def send_with_retries(
    request: Request, transport: HTTPTransport, wait: Callable[[float], None]
) -> HTTPResponse:
    attempt = 1
    while True:
        delay: float = 2 ** (attempt - 1)
        try:
            response = transport(request, 15)
        except OSError, HTTPException:
            if attempt == 3:
                raise
        else:
            if attempt == 3 or response.status not in RETRYABLE_HTTP_STATUSES:
                return response
            delay = max(delay, retry_after_seconds(response.retry_after))
            if delay > MAX_RETRY_DELAY:
                return response
        wait(delay)
        attempt += 1


def retry_after_seconds(value: str | None) -> float:
    if not value:
        return 0
    value = value.strip()
    try:
        return int(value)
    except ValueError:
        try:
            retry_time = parsedate_to_datetime(value)
        except TypeError, ValueError, OverflowError:
            return 0
        if retry_time.tzinfo is None:
            retry_time = retry_time.replace(tzinfo=UTC)
        return (retry_time - datetime.now(UTC)).total_seconds()
