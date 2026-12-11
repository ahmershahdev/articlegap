from datetime import UTC, date, datetime
from io import StringIO
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from accounts.models import User
from gaps.models import GapItem, WorkClaim, WorkContribution, WorkItem, WorkList
from gaps.progress import Counts
from gaps.ranking import DEFAULT_WEIGHTS
from gaps.runs import enqueue_run

pytestmark = pytest.mark.django_db


def make_item(work_list: WorkList, rank: int, **fields: object) -> WorkItem:
    gap, _ = GapItem.objects.get_or_create(
        run=work_list.run,
        page_id=rank,
        defaults={"rank": rank, "title": f"Article {rank}"},
    )
    return WorkItem.objects.create(work_list=work_list, gap=gap, **fields)


def test_progress_totals_and_utc_weeks_exclude_other_lists() -> None:
    organiser = User.objects.create(username="local-a", wikimedia_username="Amina")
    editor = User.objects.create(username="local-b", wikimedia_username="Bilal")
    run = enqueue_run("Semantic Web", "ur", DEFAULT_WEIGHTS)
    work_list = WorkList.objects.create(
        run=run, organiser=organiser, name="Editing group"
    )
    sunday = datetime(2026, 11, 29, 23, 59, tzinfo=UTC)
    monday = datetime(2026, 11, 30, 0, 1, tzinfo=UTC)
    claimed = make_item(work_list, 1, claimed_by=organiser)
    published = make_item(
        work_list,
        2,
        claimed_by=organiser,
        publication_detected_at=monday,
        published_title="First",
        progress_collected_at=monday,
    )
    make_item(work_list, 3, publication_detected_at=monday, published_title="Second")
    claim = WorkClaim.objects.create(work_item=claimed, editor=organiser)
    WorkClaim.objects.filter(pk=claim.pk).update(created_at=sunday)
    claim = WorkClaim.objects.create(work_item=published, editor=editor)
    WorkClaim.objects.filter(pk=claim.pk).update(created_at=monday)
    WorkContribution.objects.create(
        work_item=published,
        editor=editor,
        revision_id=3,
        edited_at=sunday,
        words_added=15,
    )
    WorkContribution.objects.create(
        work_item=published,
        editor=editor,
        revision_id=4,
        edited_at=monday,
        words_added=5,
    )
    another = WorkList.objects.create(
        run=run, organiser=organiser, name="Separate group"
    )
    separate = make_item(another, 1, claimed_by=organiser)
    WorkClaim.objects.create(work_item=separate, editor=organiser)
    WorkContribution.objects.create(
        work_item=separate,
        editor=organiser,
        revision_id=5,
        edited_at=monday,
        words_added=90,
    )

    client = Client()
    url = reverse("work-list-progress", args=[work_list.url_key])
    assert (
        url.encode()
        in client.get(reverse("work-list-detail", args=[work_list.pk])).content
    )
    response = client.get(url)
    assert response.status_code == 200
    assert response.headers["X-Robots-Tag"] == "noindex"
    assert response.context["summary"] == {
        "total": 3,
        "claimed": 1,
        "published": 2,
        "collected": 1,
    }
    assert response.context["words"] == 20
    assert {row.name: row.counts for row in response.context["editors"]} == {
        "Amina": Counts(active=1, claims=1, published=1),
        "Bilal": Counts(claims=1, words=20),
        "Unassigned": Counts(published=1),
    }
    recent, earlier = response.context["weeks"]
    assert recent.start == date(2026, 11, 30)
    assert recent.counts == Counts(claims=1, published=2, words=5)
    assert earlier.start == date(2026, 11, 23)
    assert earlier.counts == Counts(claims=1, words=15)
    assert b"1 of 2 published items checked" in response.content
    assert b"Week of 2026-11-23" in response.content
    assert b"local-a" not in response.content
    assert client.get(reverse("work-list-progress", args=[uuid4()])).status_code == 404
    assert client.post(url).status_code == 405


def test_claims_without_historical_dates_still_count_as_active() -> None:
    organiser = User.objects.create(username="organiser")
    run = enqueue_run("Semantic Web", "ur", DEFAULT_WEIGHTS)
    work_list = WorkList.objects.create(
        run=run, organiser=organiser, name="Editing group"
    )
    make_item(work_list, 1, claimed_by=organiser)
    response = Client().get(reverse("work-list-progress", args=[work_list.pk]))
    assert response.context["summary"]["claimed"] == 1
    assert response.context["weeks"] == []
    assert b"No weekly activity has been recorded yet" in response.content


def test_publication_worker_can_run_the_progress_collector(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def collect(command: str, **options: object) -> None:
        calls.append(command)

    monkeypatch.setattr(
        "gaps.management.commands.check_publications.call_command", collect
    )
    call_command("check_publications", stdout=StringIO())
    assert calls == []
    call_command("check_publications", "--with-progress", stdout=StringIO())
    assert calls == ["collect_work_progress"]
