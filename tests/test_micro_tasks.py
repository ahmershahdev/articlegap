import csv
from io import StringIO
from uuid import uuid4

import pytest
from django.http import StreamingHttpResponse
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from gaps.models import GapItem, WorkItem, WorkList
from gaps.ranking import DEFAULT_WEIGHTS
from gaps.runs import enqueue_run

pytestmark = pytest.mark.django_db


@pytest.fixture
def work_list() -> WorkList:
    run = enqueue_run("Semantic Web", "ur", DEFAULT_WEIGHTS)
    organiser = User.objects.create(username="organiser")
    return WorkList.objects.create(run=run, organiser=organiser, name="Editing group")


def add_item(work_list: WorkList, rank: int, title: str, **fields: object) -> WorkItem:
    gap = GapItem.objects.create(
        run=work_list.run, page_id=100 + rank, rank=rank, title=title
    )
    return WorkItem.objects.create(work_list=work_list, gap=gap, **fields)


def read_csv(response: StreamingHttpResponse) -> list[dict[str, str]]:
    return list(csv.DictReader(StringIO(response.getvalue().decode("utf-8-sig"))))


def test_export_uses_saved_ranks_and_unpublished_items_from_the_shared_list(
    work_list: WorkList,
) -> None:
    claimed = add_item(
        work_list,
        3,
        'Caf\u00e9, "quoted" title',
        claimed_by=User.objects.create(
            username="local-editor", wikimedia_username="ExampleEditor"
        ),
        note="Shared note stays on the work item",
    )
    add_item(
        work_list,
        2,
        "Already published",
        publication_detected_at=timezone.now(),
        published_title="Published title",
    )
    available = add_item(work_list, 1, "\uff1d1+1")
    another_list = WorkList.objects.create(
        run=work_list.run, organiser=work_list.organiser, name="Different group"
    )
    add_item(another_list, 4, "Only in another list")

    client = Client()
    export_url = reverse("work-list-micro-tasks", args=[work_list.url_key])
    detail = client.get(reverse("work-list-detail", args=[work_list.pk]))
    assert export_url.encode() in detail.content
    response = client.get(export_url, secure=True)
    assert isinstance(response, StreamingHttpResponse)
    assert response["Content-Type"] == "text/csv; charset=utf-8"
    assert response["Content-Disposition"] == (
        f'attachment; filename="articlegap-{work_list.pk}-micro-tasks.csv"'
    )
    assert response["X-Robots-Tag"] == "noindex"
    rows = read_csv(response)
    assert [row["rank"] for row in rows] == ["1", "1", "3", "3"]
    assert [row["task_type"] for row in rows] == ["lead", "infobox"] * 2
    assert [row["work_item_status"] for row in rows] == [
        "available",
        "available",
        "claimed",
        "claimed",
    ]
    assert rows[0]["english_title"] == "'\uff1d1+1"
    assert rows[2]["english_title"] == 'Caf\u00e9, "quoted" title'
    assert rows[0]["english_article_url"] == "https://en.wikipedia.org/?curid=101"
    assert "lead paragraph" in rows[0]["instruction"]
    assert "infobox" in rows[1]["instruction"]
    for row, item in zip(rows, (available, available, claimed, claimed), strict=True):
        assert row["target_language"] == "ur"
        detail_url = reverse("work-item-detail", args=[work_list.url_key, item.pk])
        assert row["work_item_url"] == f"https://testserver{detail_url}"
    assert "ExampleEditor" not in str(rows)
    assert "Shared note" not in str(rows)


def test_micro_tasks_cover_all_pages_of_a_work_list(work_list: WorkList) -> None:
    for rank in range(1, 52):
        add_item(work_list, rank, f"Article {rank}")
    client = Client()
    export_url = reverse("work-list-micro-tasks", args=[work_list.url_key])
    second_page = client.get(
        reverse("work-list-detail", args=[work_list.pk]), {"page": 2}
    )
    assert export_url.encode() in second_page.content
    response = client.get(export_url)
    assert isinstance(response, StreamingHttpResponse)
    rows = read_csv(response)
    assert len(rows) == 102
    assert rows[-1]["rank"] == "51"


def test_empty_micro_task_export_has_a_header_and_is_read_only(
    work_list: WorkList,
) -> None:
    add_item(
        work_list,
        1,
        "Already published",
        publication_detected_at=timezone.now(),
        published_title="Published title",
    )
    client = Client()
    export_url = reverse("work-list-micro-tasks", args=[work_list.pk])
    response = client.get(export_url)
    assert isinstance(response, StreamingHttpResponse)
    data = response.getvalue().decode("utf-8-sig")
    rows = list(csv.reader(StringIO(data)))
    assert len(rows) == 1
    assert rows[0][-2:] == ["task_type", "instruction"]
    assert client.post(export_url).status_code == 405
    head = client.head(export_url)
    assert isinstance(head, StreamingHttpResponse)
    assert head.status_code == 200
    assert head.getvalue() == b""
    assert (
        client.get(reverse("work-list-micro-tasks", args=[uuid4()])).status_code == 404
    )
