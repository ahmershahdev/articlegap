import json
from collections import deque
from collections.abc import Iterator
from itertools import islice
from pathlib import Path
from typing import TypedDict, cast
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from gaps.ranking import ScoreWeights
from gaps.services import ranked_gaps_for
from gaps.sources import wp1
from gaps.sources.http import HTTPResponse
from gaps.sources.mediawiki import MediaWikiClient
from gaps.sources.wp1 import Assessment, WP1Client

FIXTURES = Path(__file__).with_name("fixtures")


class Exchange(TypedDict):
    method: str
    host: str
    path: str
    params: dict[str, list[str]]
    response: dict[str, object]


class RecordedTransport:
    def __init__(self, filename: str) -> None:
        lines = (FIXTURES / filename).read_text(encoding="utf-8").splitlines()
        self.remaining = deque(cast(Exchange, json.loads(line)) for line in lines)

    def __call__(self, request: Request, timeout: float) -> HTTPResponse:
        assert self.remaining, f"Unrecorded request to {request.full_url}"
        exchange = self.remaining.popleft()
        url = urlsplit(request.full_url)
        assert (request.get_method(), url.netloc, url.path) == (
            exchange["method"],
            exchange["host"],
            exchange["path"],
        )
        query = url.query
        if request.data is not None:
            assert isinstance(request.data, bytes)
            query = request.data.decode("ascii")
        assert parse_qs(query, keep_blank_values=True) == exchange["params"]
        return HTTPResponse(200, json.dumps(exchange["response"]).encode("utf-8"))


@pytest.mark.parametrize(
    ("filename", "project", "page_size", "sample_size", "count", "leaders"),
    [
        (
            "semantic-web-ur.jsonl",
            "Semantic Web",
            500,
            None,
            7,
            ["Semantic HTML", "SAWSDL", "People Cards"],
        ),
        (
            "pakistan-ur.jsonl",
            "Pakistan",
            30,
            60,
            12,
            ["Inland Customs Line", "Operation Python", "Mortimer Wheeler"],
        ),
    ],
)
def test_ranks_recorded_projects(
    monkeypatch: pytest.MonkeyPatch,
    filename: str,
    project: str,
    page_size: int,
    sample_size: int | None,
    count: int,
    leaders: list[str],
) -> None:
    transport = RecordedTransport(filename)
    monkeypatch.setattr(wp1, "PAGE_SIZE", page_size)
    client = WP1Client(transport=transport)

    class RecordedAssessments:
        def iter_assessments(self, project: str) -> Iterator[Assessment]:
            return islice(client.iter_assessments(project), sample_size)

    monkeypatch.setattr(
        "gaps.services.WP1Client", lambda **options: RecordedAssessments()
    )
    monkeypatch.setattr(
        "gaps.services.MediaWikiClient",
        lambda **options: MediaWikiClient(transport=transport),
    )

    rows = ranked_gaps_for(project, "ur", weights=ScoreWeights(pageviews=0))

    assert [row.rank for row in rows] == list(range(1, count + 1))
    assert [row.candidate.title for row in rows[:3]] == leaders
    assert not transport.remaining
