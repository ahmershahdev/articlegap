from collections.abc import Iterable
from datetime import date
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client

from gaps.discovery import GapCandidate
from gaps.sources.mediawiki import MediaWikiError
from gaps.sources.pageviews import PageviewsError, PageviewStats
from gaps.sources.wikipedia import (
    ArticleMetadata,
    ArticleSource,
    EnglishWikipedia,
    UnsupportedLanguage,
)
from gaps.sources.wp1 import AssessmentSource, ProjectNotFound

HEADER = (
    "Rank\tArticle\tImportance\tQuality\tPageviews\tPageview coverage"
    "\tImportance score\tQuality score\tPageviews score\tScore"
)


def stub_discovery(
    monkeypatch: pytest.MonkeyPatch, result: list[GapCandidate] | Exception
) -> None:
    def discover(
        project: str,
        language: str,
        *,
        assessments: AssessmentSource,
        wikipedia: ArticleSource,
    ) -> list[GapCandidate]:
        assert (project, language) == ("Pakistan", "ur")
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr("gaps.services.find_gaps", discover)

    def metadata(
        source: EnglishWikipedia, page_ids: Iterable[int]
    ) -> dict[int, ArticleMetadata]:
        return {page_id: ArticleMetadata(1234, frozenset()) for page_id in page_ids}

    monkeypatch.setattr(EnglishWikipedia, "article_metadata", metadata)


class FakePageviews:
    def __init__(self) -> None:
        self.requests: list[tuple[str, date, date]] = []

    def get_views(self, title: str, start: date, end: date) -> PageviewStats:
        self.requests.append((title, start, end))
        if title == "Lower & different":
            return PageviewStats(99_999, 27, 30)
        return PageviewStats(None, 0, 30)


@pytest.mark.django_db
def test_cli_and_saved_page_use_the_same_ranked_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub_discovery(
        monkeypatch,
        [
            GapCandidate(9, "Lower & different", "Low-Class", "FA-Class"),
            GapCandidate(7, "First <article>", "Top-Class", "B-Class"),
        ],
    )
    pageviews = FakePageviews()
    monkeypatch.setattr("gaps.services.PageviewsClient", lambda: pageviews)
    monkeypatch.setattr("gaps.runs.PageviewsClient", lambda **options: pageviews)
    stdout = StringIO()
    call_command("find_gaps", "Pakistan", "--lang", "ur", stdout=stdout)
    assert stdout.getvalue().splitlines() == [
        HEADER,
        "1\tFirst <article>\tTop-Class\tB-Class\tUnavailable\t0/30\t50.00\t18.75\t0.00\t68.75",
        "2\tLower & different\tLow-Class\tFA-Class\t99999\t27/30\t12.50\t30.00\t20.00\t62.50",
    ]

    client = Client(enforce_csrf_checks=True)
    initial = client.get("/")
    assert initial.status_code == 200
    assert b"csrfmiddlewaretoken" in initial.content
    assert b'name="pageviews_weight"' in initial.content
    assert b"Ranked gaps" not in initial.content
    payload = {"project": "Pakistan", "language": "ur"}
    assert client.post("/", payload).status_code == 403

    response = client.post(
        "/", payload, headers={"X-CSRFToken": client.cookies["csrftoken"].value}
    )
    assert response.status_code == 302
    url = response.headers["Location"]
    queued = client.get(url)
    assert b"Queued" in queued.content
    assert b"Ranked gaps" not in queued.content
    assert len(pageviews.requests) == 2
    call_command("process_gap_runs", "--once")
    response = client.get(url)
    assert response.content.index(b"First &lt;article&gt;") < response.content.index(
        b"Lower &amp; different"
    )
    assert b"https://en.wikipedia.org/?curid=7" in response.content
    assert b"2 articles" in response.content
    assert b"27 of 30 days" in response.content
    assert b"20.00 pts" in response.content
    assert b"68.75" in response.content
    assert [title for title, _, _ in pageviews.requests] == [
        "Lower & different",
        "First <article>",
    ] * 2
    assert all((end - start).days == 29 for _, start, end in pageviews.requests)

    overrides = {
        "importance_weight": "0",
        "quality_weight": "0",
        "pageviews_weight": "100",
    }
    weighted = client.post(
        "/",
        {**payload, **overrides},
        headers={"X-CSRFToken": client.cookies["csrftoken"].value},
    )
    assert weighted.status_code == 302
    call_command("process_gap_runs", "--once")
    weighted = client.get(weighted.headers["Location"])
    assert weighted.content.index(b"Lower &amp; different") < weighted.content.index(
        b"First &lt;article&gt;"
    )
    assert b"100.00 pts" in weighted.content


def test_zero_pageview_weight_skips_lookups(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_discovery(monkeypatch, [GapCandidate(7, "Article", "Top-Class", "B-Class")])
    pageviews = FakePageviews()
    monkeypatch.setattr("gaps.services.PageviewsClient", lambda: pageviews)
    output = StringIO()
    call_command(
        "find_gaps",
        "Pakistan",
        "--pageviews-weight",
        "0",
        "--quality-weight",
        "0",
        "--importance-weight",
        "80",
        stdout=output,
    )

    assert (
        output.getvalue().splitlines()[-1]
        == "1\tArticle\tTop-Class\tB-Class\tSkipped\t-\t80.00\t0.00\t0.00\t80.00"
    )
    assert pageviews.requests == []


def test_zero_total_weight_is_reported_before_loading() -> None:
    weights = {"importance_weight": "0", "quality_weight": "0", "pageviews_weight": "0"}
    response = Client().post("/", {"project": "Pakistan", "language": "ur", **weights})
    assert response.status_code == 400
    assert b"Set at least one weight above zero." in response.content
    with pytest.raises(CommandError, match="Set at least one weight above zero"):
        call_command(
            "find_gaps",
            "Pakistan",
            "--importance-weight",
            "0",
            "--quality-weight",
            "0",
            "--pageviews-weight",
            "0",
        )


@pytest.mark.django_db
def test_empty_results_are_successful_and_cli_defaults_to_urdu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub_discovery(monkeypatch, [])
    stdout = StringIO()
    call_command("find_gaps", "Pakistan", stdout=stdout)
    assert stdout.getvalue().splitlines() == [HEADER]
    response = Client().post("/", {"project": "Pakistan", "language": "ur"})
    assert response.status_code == 302
    call_command("process_gap_runs", "--once")
    response = Client().get(response.headers["Location"])
    assert b"No gaps found" in response.content


@pytest.mark.django_db
@pytest.mark.parametrize(
    "failure",
    [
        UnsupportedLanguage("Unknown target language."),
        ProjectNotFound("Unknown WikiProject."),
        MediaWikiError("Upstream query failed."),
        PageviewsError("Pageviews unavailable."),
    ],
)
def test_reports_input_and_upstream_errors(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    stub_discovery(monkeypatch, failure)
    stdout = StringIO()
    with pytest.raises(CommandError, match=str(failure)):
        call_command("find_gaps", "Pakistan", stdout=stdout)
    assert stdout.getvalue() == ""

    response = Client().post("/", {"project": "Pakistan", "language": "ur"})
    assert response.status_code == 302
    call_command("process_gap_runs", "--once")
    response = Client().get(response.headers["Location"])
    assert response.status_code == 200
    assert b"Failed" in response.content
    assert str(failure).encode() in response.content
    assert b"Ranked gaps" not in response.content


def test_required_fields_are_checked_before_loading_results() -> None:
    response = Client().post("/", {"project": "", "language": ""})
    assert response.status_code == 400
    assert response.content.count(b"This field is required.") == 2
