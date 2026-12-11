import json
from collections import deque
from collections.abc import Iterable
from io import StringIO
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import Request

import pytest
from django.core.management import CommandError, call_command
from django.test import Client
from django.urls import reverse

from accounts.models import User
from gaps.management.commands import check_publications
from gaps.models import GapItem, GapRun, RunStatus, WorkItem, WorkList
from gaps.publications import detect_publications
from gaps.ranking import DEFAULT_WEIGHTS
from gaps.runs import enqueue_run
from gaps.sources.http import HTTPResponse
from gaps.sources.mediawiki import MediaWikiClient, MediaWikiError, QueryResponse
from gaps.sources.wikipedia import EnglishWikipedia


class WikiResponses:
    def __init__(self, *responses: QueryResponse | HTTPResponse) -> None:
        self.responses = deque(responses)
        self.requests: list[dict[str, list[str]]] = []

    def __call__(self, request: Request, timeout: float) -> HTTPResponse:
        self.requests.append(parse_qs(urlsplit(request.full_url).query))
        result = self.responses.popleft()
        if isinstance(result, HTTPResponse):
            return result
        return HTTPResponse(200, json.dumps(result).encode())


def page(page_id: int, **fields: object) -> QueryResponse:
    return {"pageid": page_id, "ns": 0, "title": f"Article {page_id}", **fields}


def response(*rows: QueryResponse) -> QueryResponse:
    return {"batchcomplete": True, "query": {"pages": list(rows)}}


def test_language_links_use_page_ids_and_keep_only_eligible_target_links() -> None:
    target = [{"lang": "ur", "title": "Target article"}]
    first = response(
        page(1, title="Renamed", langlinks=target),
        page(2, langlinks=[{"lang": "fr", "title": "Other language"}]),
        {"pageid": 3, "missing": True},
        page(4, redirect=True, langlinks=target),
        page(5, langlinks=target),
        page(6, ns=118, langlinks=target),
        page(7, title="List of cities"),
    )
    first["continue"] = {"continue": "||", "llcontinue": "7|ur"}
    last = response(
        page(5, pageprops={"disambiguation": ""}),
        page(7, title="List of cities", langlinks=[{"lang": "ur", "title": "Cities"}]),
    )
    transport = WikiResponses(first, last)
    wiki = EnglishWikipedia(MediaWikiClient(transport=transport))

    assert wiki.publication_links(range(1, 8), "ur") == {
        1: "Target article",
        7: "Cities",
    }
    assert transport.requests[0]["pageids"] == ["1|2|3|4|5|6|7"]
    assert transport.requests[0]["lllang"] == ["ur"]
    assert transport.requests[0]["prop"] == ["info|langlinks|pageprops"]
    assert transport.requests[0]["maxlag"] == ["5"]
    assert transport.requests[1]["llcontinue"] == ["7|ur"]
    assert wiki.publication_links([], "ur") == {}


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([], "omitted a requested page"),
        ([page(2)], "unexpected page ID"),
        ([page(1, langlinks=[{"lang": "ur"}])], "omitted 'title'"),
        ([page(1, langlinks={})], "invalid language links"),
    ],
)
def test_invalid_publication_responses_raise(
    rows: list[QueryResponse], message: str
) -> None:
    transport = WikiResponses(response(*rows))
    wiki = EnglishWikipedia(MediaWikiClient(transport=transport))
    with pytest.raises(MediaWikiError, match=message):
        wiki.publication_links([1], "ur")


@pytest.fixture
def organiser() -> User:
    return User.objects.create(username="organiser", wikimedia_username="Amina")


def work_list_for(run: GapRun, organiser: User) -> WorkList:
    work_list = WorkList.objects.create(run=run, organiser=organiser, name="Group")
    WorkItem.objects.bulk_create(
        [
            WorkItem(work_list=work_list, gap=gap)
            for gap in GapItem.objects.filter(run=run)
        ]
    )
    return work_list


def completed_run(language: str, count: int = 1) -> GapRun:
    run = enqueue_run("Semantic Web", language, DEFAULT_WEIGHTS)
    run.status = RunStatus.COMPLETED
    run.save(update_fields=["status"])
    GapItem.objects.bulk_create(
        [
            GapItem(
                run=run, page_id=page_id, title=f"Saved article {page_id}", rank=page_id
            )
            for page_id in range(1, count + 1)
        ]
    )
    return run


@pytest.mark.django_db
def test_worker_marks_matching_lists_done_and_closes_item_actions(
    organiser: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    urdu = completed_run("ur")
    first_list = work_list_for(urdu, organiser)
    second_list = work_list_for(urdu, organiser)
    french = work_list_for(completed_run("fr"), organiser)
    item = first_list.items.get()
    item.claimed_by = organiser
    item.note = "Review sources."
    item.revision = 2
    item.save(update_fields=["claimed_by", "note", "revision"])

    title = "\u0627\u0631\u062f\u0648 / title & subtitle"
    linked = response(
        page(1, title="Article moved", langlinks=[{"lang": "ur", "title": title}])
    )
    transport = WikiResponses(response(page(1)), linked, response(page(1)))
    monkeypatch.setattr(
        check_publications,
        "MediaWikiClient",
        lambda: MediaWikiClient(transport=transport),
    )
    output = StringIO()
    call_command("check_publications", stdout=output)
    assert "Marked 2 work items as published." in output.getvalue()
    assert [query["lllang"] for query in transport.requests] == [["fr"], ["ur"]]
    assert [query["pageids"] for query in transport.requests] == [["1"], ["1"]]

    item.refresh_from_db()
    assert item.published_title == title
    first_detection = item.publication_detected_at
    assert first_detection is not None
    assert item.claimed_by == organiser
    assert item.note == "Review sources."
    assert item.revision == 3
    assert second_list.items.get().publication_detected_at == first_detection
    assert french.items.get().publication_detected_at is None

    client = Client()
    client.force_login(organiser)
    list_url = reverse("work-list-detail", args=[first_list.pk])
    item_url = reverse("work-item-detail", args=[first_list.pk, item.pk])
    assert b"Published" in client.get(list_url).content
    detail = client.get(item_url)
    assert (
        f"https://ur.wikipedia.org/wiki/{quote(title, safe='')}"
    ).encode() in detail.content
    assert b"Review sources." in detail.content
    assert b"Release item" not in detail.content
    assert b"Save note" not in detail.content
    for action in ("claim", "release", "note"):
        assert (
            client.post(
                item_url, {"action": action, "revision": 3, "note": "Changed"}
            ).status_code
            == 409
        )

    unclaimed = second_list.items.get()
    unclaimed_url = reverse("work-item-detail", args=[second_list.pk, unclaimed.pk])
    assert b"Claim item" not in client.get(unclaimed_url).content
    assert (
        client.post(unclaimed_url, {"action": "claim", "revision": 1}).status_code
        == 409
    )
    assert len(transport.requests) == 2

    call_command("check_publications", stdout=output)
    assert "Marked 0 work items as published." in output.getvalue()
    assert transport.requests[-1]["lllang"] == ["fr"]
    item.refresh_from_db()
    assert item.publication_detected_at == first_detection
    assert item.revision == 3
    assert item.note == "Review sources."


@pytest.mark.django_db
def test_completed_batches_survive_a_failed_check_and_can_be_retried(
    organiser: User,
) -> None:
    work_list = work_list_for(completed_run("ur", count=51), organiser)
    requested: list[tuple[str, list[int]]] = []

    class Source:
        def publication_links(
            self, ids: Iterable[int], language: str
        ) -> dict[int, str]:
            pages = list(ids)
            requested.append((language, pages))
            if pages == [51]:
                raise MediaWikiError("Unavailable")
            return {1: "Published"}

    with pytest.raises(MediaWikiError, match="Unavailable"):
        detect_publications(Source())
    assert requested == [("ur", list(range(1, 51))), ("ur", [51])]
    first = work_list.items.get(gap__page_id=1)
    assert first.published_title == "Published"
    assert work_list.items.filter(publication_detected_at__isnull=True).count() == 50

    class RetriedSource:
        def publication_links(
            self, ids: Iterable[int], language: str
        ) -> dict[int, str]:
            assert language == "ur"
            assert list(ids) == list(range(2, 52))
            return {51: "Published after retry"}

    assert detect_publications(RetriedSource()) == 1
    assert (
        work_list.items.get(gap__page_id=51).published_title == "Published after retry"
    )
    assert (
        work_list.items.get(pk=first.pk).publication_detected_at
        == first.publication_detected_at
    )


@pytest.mark.django_db
def test_incomplete_response_cannot_mark_any_item_before_retry(
    organiser: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    work_list = work_list_for(completed_run("ur", count=2), organiser)
    linked = page(1, langlinks=[{"lang": "ur", "title": "Publication"}])
    transport = WikiResponses(response(linked), response(linked, page(2)))
    monkeypatch.setattr(
        check_publications,
        "MediaWikiClient",
        lambda: MediaWikiClient(transport=transport),
    )
    with pytest.raises(CommandError, match="omitted a requested page"):
        call_command("check_publications")
    assert work_list.items.filter(publication_detected_at__isnull=True).count() == 2

    call_command("check_publications", stdout=StringIO())
    assert work_list.items.get(gap__page_id=1).published_title == "Publication"
    assert work_list.items.get(gap__page_id=2).publication_detected_at is None


@pytest.mark.django_db
def test_watch_retries_after_mediawiki_errors(
    organiser: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    work_list = work_list_for(completed_run("ur"), organiser)
    transport = WikiResponses(
        HTTPResponse(400, b"temporary failure"),
        response(page(1, langlinks=[{"lang": "ur", "title": "Publication"}])),
    )
    monkeypatch.setattr(
        check_publications,
        "MediaWikiClient",
        lambda: MediaWikiClient(transport=transport),
    )
    intervals: list[int] = []

    def wait(interval: int) -> None:
        intervals.append(interval)
        if len(intervals) == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(check_publications, "sleep", wait)
    stdout, stderr = StringIO(), StringIO()
    call_command("check_publications", "--watch", stdout=stdout, stderr=stderr)
    assert intervals == [3600, 3600]
    assert "Publication check stopped" in stderr.getvalue()
    assert "Marked 1 work items as published." in stdout.getvalue()
    assert work_list.items.get().published_title == "Publication"
