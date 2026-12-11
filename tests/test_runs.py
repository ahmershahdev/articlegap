from collections.abc import Callable, Iterable
from datetime import date, timedelta
from io import StringIO
from urllib.request import Request

import pytest
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from gaps.discovery import GapCandidate
from gaps.models import GapItem, GapRun, RunPhase, RunStatus, Snapshot
from gaps.ranking import DEFAULT_WEIGHTS, ScoreWeights
from gaps.runs import (
    change_run_status,
    claim_next_run,
    enqueue_run,
    process_run,
    saved_results,
)
from gaps.sources.http import HTTPResponse, HTTPTransport
from gaps.sources.mediawiki import MediaWikiError
from gaps.sources.pageviews import PageviewsError, PageviewStats
from gaps.sources.wikipedia import ArticleMetadata, EnglishWikipedia

pytestmark = pytest.mark.django_db

CANDIDATES = [
    GapCandidate(1, "First", "Top-Class", "GA-Class"),
    GapCandidate(2, "Second", "High-Class", "B-Class"),
]


@pytest.fixture(autouse=True)
def fake_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    def metadata(
        source: EnglishWikipedia, page_ids: Iterable[int]
    ) -> dict[int, ArticleMetadata]:
        return {
            page_id: ArticleMetadata(900, frozenset({"physics"}))
            for page_id in page_ids
        }

    monkeypatch.setattr(EnglishWikipedia, "article_metadata", metadata)


class FakePageviews:
    def __init__(self, fetch: Callable[[str], PageviewStats]) -> None:
        self.fetch = fetch
        self.requests: list[tuple[str, date, date]] = []

    def get_views(self, title: str, start: date, end: date) -> PageviewStats:
        self.requests.append((title, start, end))
        return self.fetch(title)


def test_retry_resumes_after_saved_observations_and_reuses_the_date_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = enqueue_run("Pakistan", " UR ", DEFAULT_WEIGHTS)
    discoveries: list[tuple[str, str]] = []

    def discover(
        project: str, language: str, *, transport: HTTPTransport
    ) -> list[GapCandidate]:
        discoveries.append((project, language))
        return CANDIDATES

    def first_attempt(title: str) -> PageviewStats:
        if title == "Second":
            progress = Client().get(reverse("gap-run", args=[run.pk]))
            assert b"1 of 2 articles checked" in progress.content
            assert b"Ranked gaps" not in progress.content
            raise PageviewsError("Pageviews unavailable.")
        return PageviewStats(None, 0, 30)

    source = FakePageviews(first_attempt)
    monkeypatch.setattr("gaps.runs.discover_project", discover)
    monkeypatch.setattr("gaps.runs.PageviewsClient", lambda **options: source)
    call_command("process_gap_runs", "--once")

    run.refresh_from_db()
    assert run.status == RunStatus.FAILED
    assert run.phase == RunPhase.PAGEVIEWS
    assert (run.pageviews_checked, run.candidate_count) == (1, 2)
    assert run.error == "Pageviews unavailable."
    assert list(saved_results(run)) == []
    assert not Snapshot.objects.filter(run=run).exists()

    source.fetch = lambda title: PageviewStats(500, 28, 30)
    monkeypatch.setattr(
        "gaps.runs.pageview_window", lambda: (date(2000, 1, 1), date(2000, 1, 31))
    )
    url = reverse("gap-run", args=[run.pk])
    client = Client()
    assert client.post(url, {"action": "retry"}).status_code == 302
    assert client.post(url, {"action": "retry"}).status_code == 409
    call_command("process_gap_runs", "--once")

    run.refresh_from_db()
    assert run.status == RunStatus.COMPLETED
    assert run.error == ""
    assert run.pageviews_checked == 2
    assert discoveries == [("Pakistan", "ur")]
    assert [title for title, _, _ in source.requests] == ["First", "Second", "Second"]
    assert all(
        (start, end) == (run.window_start, run.window_end)
        for _, start, end in source.requests
    )
    assert [row.rank for row in saved_results(run)] == [1, 2]
    assert b"Ranked gaps" in client.get(url).content
    assert Snapshot.objects.get(run=run).gap_count == 2
    assert len(source.requests) == 3


def test_resume_metadata_skips_saved_batches(monkeypatch: pytest.MonkeyPatch) -> None:
    run = enqueue_run("Pakistan", "ur", ScoreWeights(pageviews=0))
    monkeypatch.setattr("gaps.runs.QUERY_BATCH_SIZE", 1)
    monkeypatch.setattr(
        "gaps.runs.discover_project", lambda *args, **kwargs: CANDIDATES
    )
    calls: list[int] = []

    def metadata(
        source: EnglishWikipedia, page_ids: Iterable[int]
    ) -> dict[int, ArticleMetadata]:
        (page_id,) = page_ids
        calls.append(page_id)
        if calls == [1, 2]:
            raise MediaWikiError("Metadata unavailable.")
        return {page_id: ArticleMetadata(2000, frozenset({"physics"}))}

    monkeypatch.setattr(EnglishWikipedia, "article_metadata", metadata)
    call_command("process_gap_runs", "--once")
    run.refresh_from_db()
    assert (run.status, run.phase) == (RunStatus.FAILED, RunPhase.METADATA)
    assert list(
        GapItem.objects.filter(run=run, metadata_checked=True).values_list(
            "page_id", flat=True
        )
    ) == [1]
    assert change_run_status(run.pk, "retry")
    call_command("process_gap_runs", "--once")
    run.refresh_from_db()
    assert run.status == RunStatus.COMPLETED
    assert calls == [1, 2, 2]
    assert [row.candidate.length_bytes for row in saved_results(run)] == [2000, 2000]


def test_cancel_and_resume_from_the_status_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_command(
        "find_gaps",
        "Pakistan",
        "--background",
        "--pageviews-weight",
        "0",
        stdout=StringIO(),
    )
    run = GapRun.objects.get()
    url = reverse("gap-run", args=[run.pk])
    client = Client(enforce_csrf_checks=True)
    assert b"Queued" in client.get(url).content
    assert client.post(url, {"action": "cancel"}).status_code == 403
    headers = {"X-CSRFToken": client.cookies["csrftoken"].value}
    assert (
        client.post(url, {"action": "unexpected"}, headers=headers).status_code == 400
    )
    assert client.post(url, {"action": "cancel"}, headers=headers).status_code == 302
    assert b"Resume run" in client.get(url).content
    assert claim_next_run() is None
    assert client.post(url, {"action": "resume"}, headers=headers).status_code == 302
    monkeypatch.setattr(
        "gaps.runs.discover_project", lambda *args, **kwargs: CANDIDATES
    )
    call_command("process_gap_runs", "--once")
    assert b"Ranked gaps" in client.get(url).content
    assert client.post(url, {"action": "cancel"}, headers=headers).status_code == 409


def test_expired_lease_is_reclaimed_and_the_stale_worker_cannot_publish(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = enqueue_run("Pakistan", "ur", ScoreWeights(pageviews=0))
    stale = claim_next_run()
    assert stale is not None
    assert claim_next_run() is None
    GapRun.objects.filter(pk=run.pk).update(
        lease_expires_at=timezone.now() - timedelta(seconds=1)
    )
    current = claim_next_run()
    assert current is not None and current.token != stale.token

    def forbidden_discovery(*args: object, **kwargs: object) -> list[GapCandidate]:
        pytest.fail("A stale worker must not start discovery.")

    monkeypatch.setattr("gaps.runs.discover_project", forbidden_discovery)
    process_run(stale)
    assert not GapItem.objects.filter(run=run).exists()
    monkeypatch.setattr(
        "gaps.runs.discover_project", lambda *args, **kwargs: CANDIDATES
    )
    process_run(current)
    run.refresh_from_db()
    assert run.status == RunStatus.COMPLETED
    assert len(list(saved_results(run))) == 2


def test_cancel_during_discovery_blocks_the_next_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = enqueue_run("Pakistan", "ur", DEFAULT_WEIGHTS)
    requests: list[Request] = []

    def send(request: Request, timeout: float) -> HTTPResponse:
        requests.append(request)
        return HTTPResponse(200)

    def discover(
        project: str, language: str, *, transport: HTTPTransport
    ) -> list[GapCandidate]:
        assert change_run_status(run.pk, "cancel")
        transport(Request("https://en.wikipedia.org/w/api.php"), 15)
        pytest.fail("Canceled discovery should stop before the next network request.")

    monkeypatch.setattr("gaps.runs.send", send)
    monkeypatch.setattr("gaps.runs.discover_project", discover)
    call_command("process_gap_runs", "--once")
    run.refresh_from_db()
    assert run.status == RunStatus.CANCELED
    assert requests == []
    assert not GapItem.objects.filter(run=run).exists()


def test_cancel_during_a_pageview_does_not_checkpoint_the_interrupted_lookup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = enqueue_run("Pakistan", "ur", DEFAULT_WEIGHTS)

    def fetch(title: str) -> PageviewStats:
        if title == "Second":
            assert change_run_status(run.pk, "cancel")
        return PageviewStats(100, 30, 30)

    monkeypatch.setattr(
        "gaps.runs.discover_project", lambda *args, **kwargs: CANDIDATES
    )
    source = FakePageviews(fetch)
    monkeypatch.setattr("gaps.runs.PageviewsClient", lambda **options: source)
    call_command("process_gap_runs", "--once")
    run.refresh_from_db()
    assert run.status == RunStatus.CANCELED
    assert run.pageviews_checked == 1
    assert GapItem.objects.get(run=run, page_id=2).observed_days is None
    assert change_run_status(run.pk, "resume")
    source.fetch = lambda title: PageviewStats(501, 30, 30)
    call_command("process_gap_runs", "--once")
    run.refresh_from_db()
    assert run.status == RunStatus.COMPLETED
    assert [title for title, _, _ in source.requests] == ["First", "Second", "Second"]
