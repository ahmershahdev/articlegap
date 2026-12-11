from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError
from urllib.request import Request, urlopen

USER_AGENT = "ArticleGap/0.1.0 (https://github.com/ahmershahdev/articlegap)"
MAX_RETRY_DELAY = 60
RETRYABLE_HTTP_STATUSES = {408, 429, 500, 502, 503, 504}


@dataclass(frozen=True)
class HTTPResponse:
    status: int
    body: bytes = b""
    retry_after: str | None = None


def send(request: Request, timeout: float) -> HTTPResponse:
    try:
        with urlopen(request, timeout=timeout) as response:
            return HTTPResponse(
                response.status, response.read(), response.headers.get("Retry-After")
            )
    except HTTPError as error:
        with error:
            return HTTPResponse(
                error.code, retry_after=error.headers.get("Retry-After")
            )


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
