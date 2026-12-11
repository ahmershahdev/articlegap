import json
from collections import deque
from email.message import Message
from io import BytesIO
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from gaps.sources import http
from gaps.sources.http import HTTPResponse
from gaps.sources.mediawiki import (
    ActionAPI,
    MediaWikiAPIError,
    MediaWikiClient,
    MediaWikiError,
    MediaWikiHTTPError,
)


def response(payload: object, retry_after: str | None = None) -> HTTPResponse:
    return HTTPResponse(200, json.dumps(payload).encode(), retry_after)


class ScriptedTransport:
    def __init__(self, *outcomes: HTTPResponse | OSError) -> None:
        self.outcomes = deque(outcomes)
        self.requests: list[Request] = []
        self.delays: list[float] = []
        self.client: ActionAPI = MediaWikiClient(
            transport=self, wait=self.delays.append
        )

    def __call__(self, request: Request, timeout: float) -> HTTPResponse:
        self.requests.append(request)
        assert timeout == 15
        outcome = self.outcomes.popleft()
        if isinstance(outcome, OSError):
            raise outcome
        return outcome

    def params(self, index: int) -> dict[str, list[str]]:
        request = self.requests[index]
        if request.data is None:
            return parse_qs(urlsplit(request.full_url).query, keep_blank_values=True)
        assert isinstance(request.data, bytes)
        return parse_qs(request.data.decode("ascii"), keep_blank_values=True)


def test_batches_titles_and_finishes_continuation_before_the_next_batch() -> None:
    first = {
        "query": {"pages": [{"title": "آب & ہوا"}]},
        "continue": {"continue": "||", "llcontinue": "7|ur"},
    }
    transport = ScriptedTransport(
        response(first), response({"query": {}}), response({"query": {}})
    )
    titles = ["آب & ہوا", *(f"Page {index}" for index in range(100, 150))]

    results = transport.client.iter_title_query(iter(titles), {"prop": "langlinks"})
    assert transport.requests == []
    assert next(results) == first
    assert len(transport.requests) == 1
    assert len(list(results)) == 2
    assert [transport.params(index)["titles"][0].split("|") for index in range(3)] == [
        titles[:50],
        titles[:50],
        titles[50:],
    ]
    assert transport.params(0) == {
        "action": ["query"],
        "format": ["json"],
        "formatversion": ["2"],
        "maxlag": ["5"],
        "prop": ["langlinks"],
        "titles": ["|".join(titles[:50])],
    }
    assert transport.params(1)["continue"] == ["||"]
    assert transport.params(1)["llcontinue"] == ["7|ur"]
    assert "llcontinue" not in transport.params(2)
    request = transport.requests[0]
    assert request.get_method() == "GET"
    assert request.full_url.startswith("https://en.wikipedia.org/w/api.php?")
    assert (
        request.get_header("User-agent")
        == "ArticleGap/0.1.0 (https://github.com/ahmershahdev/articlegap)"
    )


def test_uses_read_only_post_for_long_title_batches() -> None:
    transport = ScriptedTransport(response({"query": {}}))
    titles = [f"{index} {'آ' * 115}" for index in range(50)]

    list(transport.client.iter_title_query(titles, {"prop": "info"}))

    request = transport.requests[0]
    assert request.get_method() == "POST"
    assert request.get_header("Promise-non-write-api-action") == "true"
    assert transport.params(0)["titles"] == ["|".join(titles)]


def test_follows_numeric_continuation_and_returns_empty_final_batch() -> None:
    first = {
        "query": {"search": [{"title": "Oceans"}]},
        "continue": {"continue": "-||", "sroffset": 1},
    }
    second = {"batchcomplete": True}
    transport = ScriptedTransport(response(first), response(second))

    assert list(
        transport.client.iter_query({"list": "search", "srsearch": "Ocean"})
    ) == [first, second]
    assert transport.params(1)["sroffset"] == ["1"]
    assert transport.params(1)["srsearch"] == ["Ocean"]


def test_empty_title_input_avoids_requests() -> None:
    transport = ScriptedTransport()
    assert list(transport.client.iter_title_query([], {"prop": "info"})) == []
    assert transport.requests == []


@pytest.mark.parametrize(
    "endpoint",
    ["http://en.wikipedia.org/w/api.php", "https://en.wikipedia.org/w/api.php?a=b"],
)
def test_requires_a_plain_https_endpoint(endpoint: str) -> None:
    with pytest.raises(ValueError, match="HTTPS URL"):
        MediaWikiClient(endpoint)


@pytest.mark.parametrize("title", ["", "  ", "Page|Another page"])
def test_rejects_invalid_title(title: str) -> None:
    transport = ScriptedTransport()
    with pytest.raises(ValueError, match="Page titles"):
        list(transport.client.iter_title_query([title], {}))


def test_rejects_reserved_query_parameters() -> None:
    transport = ScriptedTransport()
    with pytest.raises(ValueError, match="action"):
        list(transport.client.iter_query({"action": "edit"}))
    with pytest.raises(ValueError, match="separately"):
        list(transport.client.iter_title_query(["Earth"], {"pageids": "1"}))


@pytest.mark.parametrize(
    ("outcome", "delay"),
    [
        (
            response(
                {"error": {"code": "maxlag", "info": "Waiting for replicas"}}, "8"
            ),
            8,
        ),
        (
            response(
                {"error": {"code": "maxlag", "info": "Waiting for replicas"}}, "1"
            ),
            5,
        ),
        (response({"error": {"code": "ratelimited", "info": "Slow down"}}), 1),
        (HTTPResponse(429, retry_after="12"), 12),
        (HTTPResponse(503, retry_after="invalid"), 1),
        (TimeoutError(), 1),
    ],
)
def test_retries_transient_failures(
    outcome: HTTPResponse | OSError, delay: float
) -> None:
    result: dict[str, object] = {"query": {"pages": []}}
    transport = ScriptedTransport(outcome, response(result))

    assert list(transport.client.iter_query({"titles": "Earth"})) == [result]
    assert transport.params(0) == transport.params(1)
    assert transport.delays == [delay]


def test_leaves_long_retry_after_for_a_later_run() -> None:
    transport = ScriptedTransport(
        HTTPResponse(429, retry_after="Thu, 01 Jan 2099 00:00:00 GMT")
    )

    with pytest.raises(MediaWikiHTTPError, match="429"):
        list(transport.client.iter_query({"titles": "Earth"}))
    assert transport.delays == []


def test_retry_budget_uses_backoff_and_reports_last_failure() -> None:
    transport = ScriptedTransport(
        HTTPResponse(503), HTTPResponse(503), TimeoutError("timed out")
    )

    with pytest.raises(MediaWikiError, match="request failed") as raised:
        list(transport.client.iter_query({"titles": "Earth"}))
    assert isinstance(raised.value.__cause__, TimeoutError)
    assert transport.delays == [1, 2]


def test_fails_immediately_on_permanent_api_error() -> None:
    transport = ScriptedTransport(
        response({"error": {"code": "badvalue", "info": "Invalid query"}})
    )
    with pytest.raises(MediaWikiAPIError, match="Invalid query") as raised:
        list(transport.client.iter_query({"titles": "Earth"}))
    assert raised.value.code == "badvalue"
    assert transport.delays == []


def test_fails_immediately_on_permanent_http_error() -> None:
    transport = ScriptedTransport(HTTPResponse(403))
    with pytest.raises(MediaWikiHTTPError, match="403") as raised:
        list(transport.client.iter_query({"titles": "Earth"}))
    assert raised.value.status == 403
    assert transport.delays == []


@pytest.mark.parametrize(
    ("outcome", "message"),
    [
        (HTTPResponse(200, b"<html>"), "invalid JSON"),
        (response([]), "non-object"),
        (response({}), "no query result"),
        (response({"query": []}), "invalid query object"),
        (response({"error": {"code": "badvalue"}}), "invalid API error"),
        (response({"continue": {}}), "invalid continuation"),
        (
            response({"continue": {"continue": "||", "action": "edit"}}),
            "invalid continuation",
        ),
        (
            response({"continue": {"continue": "||", "offset": True}}),
            "invalid continuation",
        ),
    ],
)
def test_rejects_malformed_responses(outcome: HTTPResponse, message: str) -> None:
    transport = ScriptedTransport(outcome)
    with pytest.raises(MediaWikiError, match=message):
        list(transport.client.iter_query({"titles": "Earth"}))
    assert transport.delays == []


def test_stops_when_continuation_would_repeat_a_request() -> None:
    repeated = response(
        {"query": {}, "continue": {"continue": "||", "cmcontinue": "next"}}
    )
    transport = ScriptedTransport(repeated, repeated)
    with pytest.raises(MediaWikiError, match="repeated"):
        list(transport.client.iter_query({"list": "categorymembers"}))
    assert len(transport.requests) == 2


@pytest.mark.parametrize("status", [200, 503])
def test_http_transport_preserves_retry_after_and_closes_response(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    class Reply(BytesIO):
        def __init__(self) -> None:
            super().__init__(b'{"query": {}}')
            self.status = status
            self.headers = Message()
            self.headers["Retry-After"] = "9"

    reply = Reply()

    def fake_urlopen(request: Request, *, timeout: float) -> Reply:
        if status != 200:
            raise HTTPError(
                request.full_url, status, "Unavailable", reply.headers, reply
            )
        return reply

    monkeypatch.setattr(http, "urlopen", fake_urlopen)
    result = http.send(Request("https://en.wikipedia.org/w/api.php"), 15)

    assert result == HTTPResponse(
        status, b'{"query": {}}' if status == 200 else b"", "9"
    )
    assert reply.closed
