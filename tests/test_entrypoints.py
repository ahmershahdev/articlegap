from datetime import date
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client

from gaps.discovery import GapCandidate
from gaps.sources.mediawiki import MediaWikiError
from gaps.sources.pageviews import PageviewsError, PageviewStats
from gaps.sources.wikipedia import ArticleSource, UnsupportedLanguage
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


class FakePageviews:
    def __init__(self) -> None:
        self.requests: list[tuple[str, date, date]] = []

    def get_views(self, title: str, start: date, end: date) -> PageviewStats:
        self.requests.append((title, start, end))
        if title == "Lower & different":
            return PageviewStats(99_999, 27, 30)
        return PageviewStats(None, 0, 30)


def test_cli_and_page_use_the_same_ranked_results(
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
    assert response.status_code == 200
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
    assert weighted.status_code == 200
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


def test_empty_results_are_successful_and_cli_defaults_to_urdu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub_discovery(monkeypatch, [])
    stdout = StringIO()
    call_command("find_gaps", "Pakistan", stdout=stdout)
    assert stdout.getvalue().splitlines() == [HEADER]
    response = Client().post("/", {"project": "Pakistan", "language": "ur"})
    assert response.status_code == 200
    assert b"No gaps found" in response.content


@pytest.mark.parametrize(
    ("failure", "status", "message"),
    [
        (
            UnsupportedLanguage("Unknown target language."),
            400,
            b"Unknown target language.",
        ),
        (ProjectNotFound("Unknown WikiProject."), 400, b"Unknown WikiProject."),
        (
            MediaWikiError("Upstream query failed."),
            502,
            b"Could not load assessments, language links or pageviews.",
        ),
        (
            PageviewsError("Pageviews unavailable."),
            502,
            b"Could not load assessments, language links or pageviews.",
        ),
    ],
)
def test_reports_input_and_upstream_errors(
    monkeypatch: pytest.MonkeyPatch, failure: Exception, status: int, message: bytes
) -> None:
    stub_discovery(monkeypatch, failure)
    stdout = StringIO()
    with pytest.raises(CommandError, match=str(failure)):
        call_command("find_gaps", "Pakistan", stdout=stdout)
    assert stdout.getvalue() == ""

    response = Client().post("/", {"project": "Pakistan", "language": "ur"})
    assert response.status_code == status
    assert message in response.content
    assert b"Ranked gaps" not in response.content


def test_required_fields_are_checked_before_loading_results() -> None:
    response = Client().post("/", {"project": "", "language": ""})
    assert response.status_code == 400
    assert response.content.count(b"This field is required.") == 2
