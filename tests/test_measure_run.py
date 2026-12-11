import json
from collections import Counter
from email.message import Message
from io import BytesIO, StringIO
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest
from django.core.management import call_command

from gaps.models import GapRun, RunStatus
from gaps.ranking import DEFAULT_WEIGHTS
from gaps.runs import enqueue_run
from gaps.sources import http


class Reply(BytesIO):
    def __init__(self, payload: object) -> None:
        super().__init__(json.dumps(payload).encode())
        self.status = 200
        self.headers = Message()


@pytest.mark.django_db
def test_measures_the_worker_and_saved_results_separately(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pending = enqueue_run("Another project", "ur", DEFAULT_WEIGHTS)
    attempts: Counter[str] = Counter()

    def urlopen(request: Request, *, timeout: float) -> Reply:
        url = urlsplit(request.full_url)
        host = url.netloc
        attempts[host] += 1
        if host == "api.wp1.openzim.org":
            if attempts[host] == 1:
                raise TimeoutError("Temporary WP1 error")
            return Reply(
                {
                    "pagination": {"page": "1", "total_pages": 1},
                    "articles": [
                        {
                            "article": "Example",
                            "article_talk": "Talk:Example",
                            "importance": "Top-Class",
                            "quality": "B-Class",
                        }
                    ],
                }
            )
        if host == "en.wikipedia.org":
            query = parse_qs(url.query)
            if "meta" in query:
                return Reply(
                    {
                        "query": {
                            "interwikimap": [
                                {
                                    "prefix": "ur",
                                    "url": "https://ur.wikipedia.org/wiki/$1",
                                    "language": "Urdu",
                                }
                            ]
                        }
                    }
                )
            if "titles" in query:
                return Reply(
                    {"query": {"pages": [{"pageid": 45, "ns": 0, "title": "Example"}]}}
                )
            assert query["pageids"] == ["45"]
            return Reply(
                {"query": {"pages": [{"pageid": 45, "ns": 0, "length": 1200}]}}
            )
        assert host == "wikimedia.org"
        start = url.path.rsplit("/", 2)[1]
        return Reply({"items": [{"timestamp": start, "views": 42}]})

    monkeypatch.setattr(http, "urlopen", urlopen)
    monkeypatch.setattr(
        "gaps.management.commands.measure_gap_run.REQUEST_INTERVAL_SECONDS", 0
    )
    output = StringIO()
    call_command("measure_gap_run", "Example project", stdout=output, stderr=StringIO())
    report = json.loads(output.getvalue())

    assert report["gap_count"] == report["pageviews_checked"] == 1
    assert (
        report["run"]["by_host"]
        == attempts
        == {"api.wp1.openzim.org": 2, "en.wikipedia.org": 3, "wikimedia.org": 1}
    )
    assert report["run"]["requests"] == 6
    assert report["reopen"]["requests"] == 0
    assert GapRun.objects.get(pk=report["run_id"]).status == RunStatus.COMPLETED
    pending.refresh_from_db()
    assert pending.status == RunStatus.QUEUED


def test_request_count_can_pace_requests_and_stops_after_the_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = 100.0
    calls: list[float] = []

    def tick(seconds: float) -> None:
        nonlocal now
        now += seconds

    def urlopen(request: Request, *, timeout: float) -> Reply:
        calls.append(now)
        return Reply({})

    monkeypatch.setattr(http, "monotonic", lambda: now)
    monkeypatch.setattr(http, "sleep", tick)
    monkeypatch.setattr(http, "urlopen", urlopen)
    request = Request("https://example.org/")

    with http.count_requests(minimum_interval=0.35) as count:
        http.send(request, 5)
        http.send(request, 5)
    http.send(request, 5)

    assert calls == pytest.approx([100, 100.35, 100.35])
    assert count == {"example.org": 2}
