from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client

from gaps.discovery import GapCandidate
from gaps.sources.mediawiki import MediaWikiError
from gaps.sources.wikipedia import ArticleSource, UnsupportedLanguage
from gaps.sources.wp1 import AssessmentSource, ProjectNotFound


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
    stdout = StringIO()
    call_command("find_gaps", "Pakistan", "--lang", "ur", stdout=stdout)
    assert stdout.getvalue().splitlines() == [
        "Rank\tArticle\tImportance\tQuality",
        "1\tFirst <article>\tTop-Class\tB-Class",
        "2\tLower & different\tLow-Class\tFA-Class",
    ]

    client = Client(enforce_csrf_checks=True)
    initial = client.get("/")
    assert initial.status_code == 200
    assert b"csrfmiddlewaretoken" in initial.content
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


def test_empty_results_are_successful_and_cli_defaults_to_urdu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub_discovery(monkeypatch, [])
    stdout = StringIO()
    call_command("find_gaps", "Pakistan", stdout=stdout)
    assert stdout.getvalue().splitlines() == ["Rank\tArticle\tImportance\tQuality"]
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
            b"Could not load assessments or language links.",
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
