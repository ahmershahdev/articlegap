import json
from collections.abc import Iterable
from datetime import UTC, datetime
from io import StringIO
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest
from django.core.management import CommandError, call_command
from django.test import Client
from django.urls import reverse

from accounts.models import User
from gaps.models import GapItem, RunStatus, WorkClaim, WorkItem, WorkList
from gaps.progress_collection import collect_progress
from gaps.ranking import DEFAULT_WEIGHTS
from gaps.runs import enqueue_run
from gaps.sources.http import HTTPResponse
from gaps.sources.mediawiki import MediaWikiClient, MediaWikiError
from gaps.sources.progress import ProgressWikipedia, WikiRevision, count_words

START = datetime(2026, 11, 23, tzinfo=UTC)
END = datetime(2026, 12, 7, tzinfo=UTC)


def test_counts_rendered_words_without_tags_citations_or_infoboxes() -> None:
    assert (
        count_words(
            "<p>word <b>length</b> and tool<em>forge</em>.</p>"
            "<table><tr><td>ignored labels</td></tr></table>"
            '<p>\u06a9\u0650\u062a\u0627\u0628\n\u0627\u0648\u0631<sup>[1]</sup> \u0642\u0644\u0645.<br class="noprint">Next</p>'
            '<div class="reflist"><div>Reference</div></div>'
        )
        == 8
    )


@pytest.fixture
def published_item() -> WorkItem:
    user = User.objects.create(username="organiser", wikimedia_id=101)
    run = enqueue_run("Semantic Web", "ur", DEFAULT_WEIGHTS)
    run.status = RunStatus.COMPLETED
    run.save(update_fields=["status"])
    work_list = WorkList.objects.create(run=run, organiser=user, name="Editing group")
    WorkList.objects.filter(pk=work_list.pk).update(created_at=START)
    work_list.refresh_from_db()
    gap = GapItem.objects.create(run=run, page_id=3, rank=1, title="English item")
    return WorkItem.objects.create(
        work_list=work_list,
        gap=gap,
        claimed_by=user,
        publication_detected_at=END,
        published_title="Target article",
    )


@pytest.mark.django_db
def test_command_collects_actual_member_edits_with_continuation(
    published_item: WorkItem, monkeypatch: pytest.MonkeyPatch
) -> None:
    author = User.objects.create(username="author", wikimedia_id=202)
    published_item.work_list.editors.add(author)
    parsed_revisions: list[int] = []
    queries: list[dict[str, list[str]]] = []

    def transport(request: Request, timeout: float) -> HTTPResponse:
        params = parse_qs(urlsplit(request.full_url).query)
        queries.append(params)
        if params["action"] == ["parse"]:
            revision_id = int(params["oldid"][0])
            parsed_revisions.append(revision_id)
            size = {12: 2, 13: 7, 14: 6}[revision_id]
            result: dict[str, object] = {
                "parse": {
                    "pageid": 99,
                    "revid": revision_id,
                    "text": "<p>" + "word " * size + "</p>",
                }
            }
        elif "guscentralids" in params:
            assert set(params["guscentralids"][0].split("|")) == {"101", "202"}
            result = {
                "query": {
                    "globalusers": [
                        {"centralid": 101, "localinfo": {"attached": False}},
                        {
                            "centralid": 202,
                            "localinfo": {"attached": True, "localid": 8},
                        },
                    ]
                }
            }
        else:
            assert params["titles"] == ["Target article"]
            assert params["rvstart"] == ["2026-11-23T00:00:00Z"]
            assert params["rvend"] == ["2026-12-07T00:00:00Z"]
            if "rvcontinue" in params:
                rows = [
                    {
                        "revid": 14,
                        "parentid": 13,
                        "timestamp": "2026-12-03T00:00:00Z",
                        "userid": 8,
                    },
                    {
                        "revid": 15,
                        "parentid": 14,
                        "timestamp": "2026-12-04T00:00:00Z",
                        "userhidden": True,
                    },
                    {
                        "revid": 16,
                        "parentid": 15,
                        "timestamp": "2026-12-05T00:00:00Z",
                        "userid": 202,
                    },
                ]
                result = {}
            else:
                rows = [
                    {
                        "revid": 12,
                        "parentid": 0,
                        "timestamp": "2026-11-26T00:00:00Z",
                        "userid": 12,
                    },
                    {
                        "revid": 13,
                        "parentid": 12,
                        "timestamp": "2026-11-28T00:00:00Z",
                        "userid": 8,
                    },
                ]
                result = {"continue": {"continue": "||", "rvcontinue": "next"}}
            result["query"] = {"pages": [{"pageid": 99, "ns": 0, "revisions": rows}]}
        return HTTPResponse(200, json.dumps(result).encode())

    def wikipedia(language: str) -> ProgressWikipedia:
        assert language == "ur"
        return ProgressWikipedia(MediaWikiClient(transport=transport))

    monkeypatch.setattr(ProgressWikipedia, "for_language", wikipedia)
    stdout = StringIO()
    call_command("collect_work_progress", stdout=stdout)
    assert "Collected word estimates for 1 work items." in stdout.getvalue()
    contribution = published_item.contributions.get()
    assert contribution.editor == author
    assert contribution.words_added == 5
    assert contribution.revision_id == 13
    assert contribution.edited_at == datetime(2026, 11, 28, tzinfo=UTC)
    assert sorted(parsed_revisions) == [12, 13, 14]
    assert all(query["maxlag"] == ["5"] for query in queries)
    published_item.refresh_from_db()
    assert published_item.progress_collected_at is not None
    count = len(queries)
    call_command("collect_work_progress", stdout=stdout)
    assert len(queries) == count


class OfflineSource:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def local_accounts(self, central_ids: Iterable[int]) -> dict[int, int]:
        assert list(central_ids) == [101]
        return {101: 8}

    def revisions(
        self, title: str, start: datetime, end: datetime
    ) -> list[WikiRevision]:
        return [
            WikiRevision(99, 1, 0, 8, START),
            WikiRevision(99, 2, 1, 8, END),
        ]

    def word_count(self, page_id: int, revision_id: int) -> int | None:
        if revision_id == 2:
            if self.fail:
                raise MediaWikiError("Check failed")
            return None
        return {0: 0, 1: 4}[revision_id]


@pytest.mark.django_db
def test_failed_collection_retries_without_partial_credit(
    published_item: WorkItem,
) -> None:
    def fail_on_first_call(language: str) -> OfflineSource:
        return OfflineSource(fail=True)

    with pytest.MonkeyPatch.context() as patches:
        patches.setattr(ProgressWikipedia, "for_language", fail_on_first_call)
        with pytest.raises(CommandError, match="Could not finish"):
            call_command("collect_work_progress", stdout=StringIO(), stderr=StringIO())
    published_item.refresh_from_db()
    assert published_item.progress_collected_at is None
    assert not published_item.contributions.exists()
    assert collect_progress(published_item.work_list, OfflineSource()) == 1
    assert published_item.contributions.get().words_added == 4


@pytest.mark.django_db
def test_claim_events_record_only_successes_including_after_release(
    published_item: WorkItem,
) -> None:
    item = published_item
    item.publication_detected_at = None
    item.published_title = ""
    item.claimed_by = None
    item.save(
        update_fields=["publication_detected_at", "published_title", "claimed_by"]
    )
    client = Client()
    client.force_login(item.work_list.organiser)
    url = reverse("work-item-detail", args=[item.work_list_id, item.pk])
    assert client.post(url, {"action": "claim", "revision": 0}).status_code == 302
    assert client.post(url, {"action": "claim", "revision": 0}).status_code == 409
    assert client.post(url, {"action": "release", "revision": 1}).status_code == 302
    assert client.post(url, {"action": "claim", "revision": 2}).status_code == 302
    assert list(WorkClaim.objects.values_list("editor_id", flat=True)) == [
        item.work_list.organiser_id,
        item.work_list.organiser_id,
    ]
