import json
from collections import deque
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from gaps.sources.http import HTTPResponse
from gaps.sources.wp1 import (
    Assessment,
    AssessmentSource,
    ProjectNotFound,
    WP1Client,
    WP1Error,
)


def article(
    title: str, importance: str = "Unknown-Class", quality: str = "Unassessed-Class"
) -> dict[str, str]:
    return {
        "article": title,
        "article_talk": f"Talk:{title}",
        "importance": importance,
        "quality": quality,
    }


def page(*rows: object, current: str | int = 1, total_pages: int = 1) -> HTTPResponse:
    body = {
        "articles": rows,
        "pagination": {"page": current, "total_pages": total_pages},
    }
    return HTTPResponse(200, json.dumps(body).encode())


class FakeWP1Transport:
    def __init__(self, *results: HTTPResponse | OSError) -> None:
        self.results = deque(results)
        self.requests: list[Request] = []
        self.waits: list[float] = []
        self.client: AssessmentSource = WP1Client(
            transport=self, wait=self.waits.append
        )

    def __call__(self, request: Request, timeout: float) -> HTTPResponse:
        assert timeout == 15
        self.requests.append(request)
        result = self.results.popleft()
        if isinstance(result, OSError):
            raise result
        return result


def test_streams_main_namespace_assessments_across_pages() -> None:
    first = article("Star Trek: Voyager", "High-Class", "B-Class")
    other_namespace = {
        "article": "Category:Ships",
        "article_talk": "Category talk:Ships",
        "quality": "Category-Class",
        "importance": "NA-Class",
    }
    fake = FakeWP1Transport(
        page(first, total_pages=3),
        page(other_namespace, current="2", total_pages=3),
        page(
            first,
            article("List of starships", "Top-Class", "FL-Class"),
            article("Île de Sein"),
            current="3",
            total_pages=3,
        ),
    )

    results = fake.client.iter_assessments("  Maritime history & culture  ")
    assert fake.requests == []
    assert next(results) == Assessment("Star Trek: Voyager", "High-Class", "B-Class")
    assert len(fake.requests) == 1
    assert list(results) == [
        Assessment("List of starships", "Top-Class", "FL-Class"),
        Assessment("Île de Sein", "Unknown-Class", "Unassessed-Class"),
    ]
    urls = [urlsplit(request.full_url) for request in fake.requests]
    assert all(url.netloc == "api.wp1.openzim.org" for url in urls)
    assert all(
        url.path == "/v1/projects/Maritime_history_%26_culture/articles" for url in urls
    )
    assert [parse_qs(url.query) for url in urls] == [
        {"page": [str(index)], "numRows": ["500"]} for index in range(1, 4)
    ]
    user_agent = fake.requests[0].get_header("User-agent")
    assert user_agent is not None and user_agent.startswith("ArticleGap/")


def test_empty_project_is_distinct_from_an_unknown_project() -> None:
    empty = FakeWP1Transport(page(total_pages=0))
    assert list(empty.client.iter_assessments("Pakistan")) == []

    unknown = FakeWP1Transport(HTTPResponse(404))
    with pytest.raises(ProjectNotFound, match="Unknown_Project"):
        list(unknown.client.iter_assessments("Unknown Project"))
    assert unknown.waits == []


@pytest.mark.parametrize("project", ["   ", "..", "Project/Task force"])
def test_rejects_invalid_project_identifiers(project: str) -> None:
    fake = FakeWP1Transport()
    with pytest.raises(ValueError, match="project identifier"):
        list(fake.client.iter_assessments(project))


def test_retries_the_failed_page_without_restarting() -> None:
    fake = FakeWP1Transport(
        page(article("One"), total_pages=2),
        HTTPResponse(429, retry_after="4"),
        TimeoutError(),
        page(article("Two"), current="2", total_pages=2),
    )
    assert [item.title for item in fake.client.iter_assessments("Pakistan")] == [
        "One",
        "Two",
    ]
    assert fake.waits == [4, 2]
    assert len(fake.requests) == 4
    assert len({request.full_url for request in fake.requests[1:]}) == 1


@pytest.mark.parametrize(
    "outcome", [HTTPResponse(403), HTTPResponse(503, retry_after="120")]
)
def test_fails_without_waiting_when_no_retry_is_due(outcome: HTTPResponse) -> None:
    fake = FakeWP1Transport(outcome)
    with pytest.raises(WP1Error, match=f"HTTP {outcome.status}"):
        list(fake.client.iter_assessments("Pakistan"))
    assert fake.waits == []


@pytest.mark.parametrize(
    ("outcome", "message"),
    [
        (HTTPResponse(200, b"<html>"), "invalid JSON"),
        (HTTPResponse(200, b"{}"), "invalid article page"),
        (page(article("One"), current="2"), "invalid pagination"),
        (page(total_pages=2), "inconsistent article page"),
        (page({"article": "One"}), "without a talk page title"),
        (page(article("One", "")), "blank title or rating"),
    ],
)
def test_reports_malformed_results(outcome: HTTPResponse, message: str) -> None:
    fake = FakeWP1Transport(outcome)
    with pytest.raises(WP1Error, match=message):
        list(fake.client.iter_assessments("Pakistan"))
    assert fake.waits == []
