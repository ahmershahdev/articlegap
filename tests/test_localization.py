import pytest
from django.test import Client
from django.urls import reverse

from accounts.models import User
from gaps.models import GapItem, GapRun, RunStatus, WorkItem, WorkList
from gaps.ranking import DEFAULT_WEIGHTS
from gaps.runs import enqueue_run

pytestmark = pytest.mark.django_db


@pytest.fixture
def completed_run() -> GapRun:
    run = enqueue_run("Semantic Web", "fr", DEFAULT_WEIGHTS)
    run.status = RunStatus.COMPLETED
    run.candidate_count = 1
    run.save(update_fields=["status", "candidate_count"])
    GapItem.objects.create(run=run, page_id=51, rank=1, title="Example article")
    return run


def test_language_switch_keeps_the_saved_url_and_target_language(
    completed_run: GapRun,
) -> None:
    client = Client(enforce_csrf_checks=True)
    url = reverse("gap-run", args=[completed_run.pk], query={"min_length": ""})
    english = client.get(url)
    assert b'<html lang="en" dir="ltr">' in english.content
    assert b"Filter results" in english.content

    csrf = {"X-CSRFToken": client.cookies["csrftoken"].value}
    switch = client.post(
        reverse("set_language"), {"language": "ur", "next": url}, headers=csrf
    )
    assert switch.status_code == 302
    assert switch.headers["Location"] == url
    urdu = client.get(url)
    assert b'<html lang="ur" dir="rtl">' in urdu.content
    assert (
        "\u0646\u062a\u0627\u0626\u062c \u0686\u06be\u0627\u0646\u0679\u06cc\u06ba".encode()
        in urdu.content
    )
    assert b"Example article" in urdu.content
    completed_run.refresh_from_db()
    assert completed_run.language == "fr"


def test_work_list_has_translated_status_and_unchanged_work_item_links(
    completed_run: GapRun,
) -> None:
    client = Client()
    organiser = User.objects.create(username="example-user")
    work_list = WorkList.objects.create(
        run=completed_run, name="Editing group", organiser=organiser
    )
    item = WorkItem.objects.create(
        work_list=work_list, gap=completed_run.gapitem_set.get()
    )
    item_url = reverse("work-item-detail", args=[work_list.url_key, item.pk])
    page = client.get(
        reverse("work-list-detail", args=[work_list.pk]),
        headers={"Accept-Language": "ur"},
    )
    assert b'<html lang="ur" dir="rtl">' in page.content
    assert b"Editing group" in page.content
    assert "\u062f\u0633\u062a\u06cc\u0627\u0628".encode() in page.content
    assert item_url.encode() in page.content
