import json
from collections import deque
from datetime import UTC, date, datetime
from unittest.mock import Mock
from urllib.request import Request

import pytest
from django.core.cache.backends.locmem import LocMemCache

from gaps.sources.http import HTTPResponse
from gaps.sources.pageviews import (
    PageviewsClient,
    PageviewsError,
    PageviewsSource,
    PageviewStats,
)

START = date(2024, 1, 30)
END = date(2024, 2, 1)


def response(*daily_rows: tuple[str, int]) -> HTTPResponse:
    payload = {
        "items": [
            {"timestamp": timestamp, "views": views} for timestamp, views in daily_rows
        ]
    }
    return HTTPResponse(200, json.dumps(payload).encode())


class ScriptedTransport:
    def __init__(self, *responses: HTTPResponse | OSError) -> None:
        self.responses = deque(responses)
        self.requests: list[Request] = []
        self.waits: list[float] = []

    def __call__(self, request: Request, timeout: float) -> HTTPResponse:
        assert timeout == 15
        self.requests.append(request)
        outcome = self.responses.popleft()
        if isinstance(outcome, OSError):
            raise outcome
        return outcome

    def client(self, cache: LocMemCache) -> PageviewsSource:
        return PageviewsClient(
            cache_backend=cache, transport=self, wait=self.waits.append
        )


@pytest.fixture
def view_cache() -> LocMemCache:
    backend = LocMemCache("pageviews-tests", {})
    backend.clear()
    return backend


def test_fetches_an_inclusive_window_and_reuses_its_cached_total(
    view_cache: LocMemCache, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = Mock(wraps=view_cache.set)
    monkeypatch.setattr(view_cache, "set", store)
    transport = ScriptedTransport(
        response(("2024020100", 3), ("2024013000", 7), ("2024013100", 0))
    )

    result = transport.client(view_cache).get_views(" São Paulo/History ", START, END)
    assert result == PageviewStats(10, 3, 3)
    assert (
        transport.client(view_cache).get_views("São_Paulo/History", START, END)
        == result
    )
    (request,) = transport.requests
    assert request.full_url == (
        "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
        "en.wikipedia.org/all-access/user/S%C3%A3o_Paulo%2FHistory/daily/2024013000/2024020100"
    )
    assert request.get_method() == "GET"
    assert (
        request.get_header("User-agent")
        == "ArticleGap/0.1.0 (https://github.com/ahmershahdev/articlegap)"
    )
    assert store.call_args.kwargs["timeout"] == 86_400


def test_separates_cache_entries_by_title_and_each_window_boundary(
    view_cache: LocMemCache,
) -> None:
    transport = ScriptedTransport(*(HTTPResponse(404) for _ in range(4)))
    client = transport.client(view_cache)
    client.get_views("Article", START, END)
    client.get_views("Another article", START, END)
    client.get_views("Article", date(2024, 1, 31), END)
    client.get_views("Article", START, date(2024, 1, 31))
    assert len({request.full_url for request in transport.requests}) == 4


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        (HTTPResponse(404), PageviewStats(None, 0, 3)),
        (response(), PageviewStats(None, 0, 3)),
        (response(("2024013000", 0)), PageviewStats(0, 1, 3)),
        (response(("2024013000", 5), ("2024020100", 7)), PageviewStats(12, 2, 3)),
    ],
)
def test_preserves_partial_coverage_and_caches_it_briefly(
    view_cache: LocMemCache,
    monkeypatch: pytest.MonkeyPatch,
    outcome: HTTPResponse,
    expected: PageviewStats,
) -> None:
    store = Mock(wraps=view_cache.set)
    monkeypatch.setattr(view_cache, "set", store)
    transport = ScriptedTransport(outcome)
    client = transport.client(view_cache)

    assert client.get_views("Article", START, END) == expected
    assert client.get_views("Article", START, END) == expected
    assert len(transport.requests) == 1
    assert store.call_args.kwargs["timeout"] == 300


def test_retries_transient_failures_and_reports_the_last_one(
    view_cache: LocMemCache,
) -> None:
    transport = ScriptedTransport(
        HTTPResponse(429, retry_after="3"),
        TimeoutError(),
        HTTPResponse(503),
        response(("2024013000", 5)),
    )
    client = transport.client(view_cache)

    with pytest.raises(PageviewsError, match="503"):
        client.get_views("Article", START, END)
    assert transport.waits == [3, 2]
    assert client.get_views("Article", START, END) == PageviewStats(5, 1, 3)
    assert len(transport.requests) == 4


@pytest.mark.parametrize(
    ("outcome", "message"),
    [
        (HTTPResponse(403), "HTTP 403"),
        (HTTPResponse(503, retry_after="120"), "HTTP 503"),
        (HTTPResponse(200, b"<html>"), "invalid JSON"),
        (HTTPResponse(200, b'{"items":{}}'), "no item list"),
        (
            HTTPResponse(200, b'{"items":[{"timestamp":"2024013000","views":true}]}'),
            "invalid view count",
        ),
        (response(("2024013000", -1)), "invalid view count"),
        (response(("2024013001", 1)), "invalid daily timestamp"),
        (response(("2024023000", 1)), "invalid daily timestamp"),
        (response(("2024013000", 1), ("2024013000", 2)), "duplicate or out-of-window"),
        (response(("2024020200", 1)), "duplicate or out-of-window"),
    ],
)
def test_does_not_cache_failed_or_malformed_responses(
    view_cache: LocMemCache, outcome: HTTPResponse, message: str
) -> None:
    transport = ScriptedTransport(outcome, response(("2024020100", 8)))
    client = transport.client(view_cache)

    with pytest.raises(PageviewsError, match=message):
        client.get_views("Article", START, END)
    assert transport.waits == []
    assert client.get_views("Article", START, END) == PageviewStats(8, 1, 3)


@pytest.mark.parametrize(
    ("title", "start", "end"),
    [
        ("__", START, END),
        ("..", START, END),
        ("Article", END, START),
        ("Article", date(2015, 6, 30), END),
        ("Article", START, datetime.now(UTC).date()),
    ],
)
def test_rejects_invalid_titles_and_windows_before_requesting(
    view_cache: LocMemCache, title: str, start: date, end: date
) -> None:
    transport = ScriptedTransport()
    with pytest.raises(ValueError):
        transport.client(view_cache).get_views(title, start, end)
    assert transport.requests == []
