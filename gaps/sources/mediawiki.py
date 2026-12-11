import json
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from itertools import batched
from time import sleep
from typing import Protocol, cast
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

ENGLISH_WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "ArticleGap/0.1.0 (https://github.com/ahmershahdev/articlegap)"
TITLE_BATCH_SIZE = 50
MAX_GET_URL_LENGTH = 7000
MAX_RETRY_DELAY = 60
RETRYABLE_HTTP_STATUSES = {408, 429, 500, 502, 503, 504}
RETRYABLE_API_CODES = {"maxlag", "ratelimited"}
QUERY_DEFAULTS = {
    "action": "query",
    "format": "json",
    "formatversion": "2",
    "maxlag": "5",
}
RESERVED_PARAMS = QUERY_DEFAULTS.keys() | {
    "continue",
    "rawcontinue",
    "errorformat",
    "callback",
}

type QueryParams = Mapping[str, str]
type QueryResponse = dict[str, object]


class ActionAPI(Protocol):
    def iter_query(self, params: QueryParams) -> Iterator[QueryResponse]: ...

    def iter_title_query(
        self, titles: Iterable[str], params: QueryParams
    ) -> Iterator[QueryResponse]: ...


class MediaWikiError(Exception):
    pass


class MediaWikiAPIError(MediaWikiError):
    def __init__(self, code: str, info: str) -> None:
        self.code = code
        super().__init__(f"MediaWiki API error ({code}): {info}")


class MediaWikiHTTPError(MediaWikiError):
    def __init__(self, status: int) -> None:
        self.status = status
        super().__init__(f"MediaWiki returned HTTP {status}.")


@dataclass(frozen=True)
class HTTPResponse:
    status: int
    body: bytes = b""
    retry_after: str | None = None


def _send(request: Request, timeout: float) -> HTTPResponse:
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


class MediaWikiClient:
    def __init__(
        self,
        endpoint: str = ENGLISH_WIKIPEDIA_API,
        *,
        transport: Callable[[Request, float], HTTPResponse] = _send,
        wait: Callable[[float], None] = sleep,
    ) -> None:
        url = urlsplit(endpoint)
        if url.scheme != "https" or not url.hostname or url.query or url.fragment:
            raise ValueError(
                "The MediaWiki endpoint must be an HTTPS URL without a query or fragment."
            )
        self._endpoint = endpoint
        self._transport = transport
        self._wait = wait

    def iter_query(self, params: QueryParams) -> Iterator[QueryResponse]:
        if reserved := RESERVED_PARAMS.intersection(params):
            raise ValueError(
                f"The client manages these query parameters: {', '.join(sorted(reserved))}"
            )

        base_params = {**params, **QUERY_DEFAULTS}
        continuation: dict[str, str] = {}
        seen_tokens: set[frozenset[tuple[str, str]]] = set()
        while True:
            payload = self._request({**base_params, **continuation})
            continuation = _continuation(payload, base_params)
            if not isinstance(payload.get("query", {}), dict):
                raise MediaWikiError("MediaWiki returned an invalid query object.")
            if (
                "query" not in payload
                and payload.get("batchcomplete") is not True
                and not continuation
            ):
                raise MediaWikiError("MediaWiki returned no query result.")

            if continuation:
                tokens = frozenset(continuation.items())
                if tokens in seen_tokens:
                    raise MediaWikiError("MediaWiki repeated a continuation token.")
                seen_tokens.add(tokens)
            yield payload
            if not continuation:
                return

    def iter_title_query(
        self, titles: Iterable[str], params: QueryParams
    ) -> Iterator[QueryResponse]:
        if isinstance(titles, str):
            raise TypeError("Pass an iterable of page titles, not a single string.")
        if {"titles", "pageids", "revids"}.intersection(params):
            raise ValueError("Pass page titles separately from the query parameters.")
        for batch in batched(titles, TITLE_BATCH_SIZE):
            if any(not title.strip() or "|" in title for title in batch):
                raise ValueError(
                    "Page titles must be non-empty and cannot contain '|'."
                )
            yield from self.iter_query({**params, "titles": "|".join(batch)})

    def _request(self, params: QueryParams) -> QueryResponse:
        request = self._build_request(params)
        attempt = 1
        while True:
            retry_after = None
            minimum_delay = 0
            try:
                response = self._transport(request, 15)
            except (OSError, HTTPException) as cause:
                failure: MediaWikiError = MediaWikiError("MediaWiki request failed.")
                failure.__cause__ = cause
            else:
                retry_after = response.retry_after
                if response.status == 200:
                    payload = _decode_response(response.body)
                    if "error" not in payload:
                        return payload
                    failure = _api_error(payload["error"])
                    if failure.code not in RETRYABLE_API_CODES:
                        raise failure
                    if failure.code == "maxlag":
                        minimum_delay = 5
                else:
                    failure = MediaWikiHTTPError(response.status)
                    if response.status not in RETRYABLE_HTTP_STATUSES:
                        raise failure

            if attempt == 3:
                raise failure
            delay = max(
                2 ** (attempt - 1), minimum_delay, _retry_after_seconds(retry_after)
            )
            if delay > MAX_RETRY_DELAY:
                raise failure
            self._wait(delay)
            attempt += 1

    def _build_request(self, params: QueryParams) -> Request:
        encoded = urlencode(params)
        url = f"{self._endpoint}?{encoded}"
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if len(url) <= MAX_GET_URL_LENGTH:
            return Request(url, headers=headers)
        headers["Promise-Non-Write-API-Action"] = "true"
        return Request(self._endpoint, data=encoded.encode("ascii"), headers=headers)


def _decode_response(body: bytes) -> QueryResponse:
    try:
        payload: object = json.loads(body)
    except ValueError as error:
        raise MediaWikiError("MediaWiki returned invalid JSON.") from error
    if not isinstance(payload, dict):
        raise MediaWikiError("MediaWiki returned a non-object JSON response.")
    return cast(QueryResponse, payload)


def _continuation(payload: QueryResponse, base: QueryParams) -> dict[str, str]:
    if "continue" not in payload:
        return {}
    tokens = payload["continue"]
    if not isinstance(tokens, dict) or "continue" not in tokens:
        raise MediaWikiError("MediaWiki returned invalid continuation data.")
    continuation: dict[str, str] = {}
    for key, value in tokens.items():
        collides = key != "continue" and (key in base or key in RESERVED_PARAMS)
        if collides or not (isinstance(value, str) or type(value) is int):
            raise MediaWikiError("MediaWiki returned invalid continuation data.")
        continuation[key] = str(value)
    return continuation


def _api_error(error: object) -> MediaWikiAPIError:
    if isinstance(error, dict):
        code = error.get("code")
        info = error.get("info")
        if isinstance(code, str) and isinstance(info, str):
            return MediaWikiAPIError(code, info)
    raise MediaWikiError("MediaWiki returned an invalid API error.")


def _retry_after_seconds(value: str | None) -> float:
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
