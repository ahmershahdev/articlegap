from uuid import uuid4

import pytest
from django.db import IntegrityError, transaction
from django.test import Client
from django.urls import reverse

from accounts.models import User
from gaps.models import GapItem, GapRun, RunStatus, WorkItem, WorkList, WorkListRole
from gaps.ranking import DEFAULT_WEIGHTS
from gaps.runs import enqueue_run

pytestmark = pytest.mark.django_db


@pytest.fixture
def run() -> GapRun:
    run = enqueue_run("Semantic Web", "ur", DEFAULT_WEIGHTS)
    run.status = RunStatus.COMPLETED
    run.candidate_count = 3
    run.save(update_fields=["status", "candidate_count"])
    for rank, importance in ((3, "High"), (1, "High"), (2, "Mid")):
        GapItem.objects.create(
            run=run,
            page_id=rank,
            rank=rank,
            title=f"Article {rank}",
            importance=importance,
            quality="Start",
        )
    return run


@pytest.fixture
def organiser() -> User:
    return User.objects.create(username="local-organiser", wikimedia_username="Amina")


def create_list(client: Client, run: GapRun, **query: str) -> str:
    url = reverse("work-list-create", args=[run.pk], query=query)
    response = client.post(url, {"name": "  Editing group  "})
    assert response.status_code == 302
    return response.headers["Location"]


def test_create_list_from_the_filtered_results_and_share_it(
    run: GapRun, organiser: User
) -> None:
    client = Client()
    client.force_login(organiser)
    query = {"importance": "High"}
    results = client.get(reverse("gap-run", args=[run.pk], query=query))
    create_url = reverse("work-list-create", args=[run.pk], query=query)
    assert results.context["work_list_url"] == create_url
    assert create_url.encode() in results.content

    preview = client.get(create_url)
    assert preview.status_code == 200
    assert preview.context["count"] == 2
    assert WorkList.objects.count() == 0
    shared_url = create_list(client, run, **query)
    work_list = WorkList.objects.get()
    assert work_list.name == "Editing group"
    assert work_list.run == run
    assert work_list.role_for(organiser) == WorkListRole.ORGANISER
    assert not work_list.editors.exists()
    assert shared_url == reverse("work-list-detail", args=[work_list.pk])

    visitor = Client().get(shared_url)
    assert visitor.status_code == 200
    assert visitor.context["role"] is None
    assert [item.gap.rank for item in visitor.context["page"]] == [1, 3]
    assert visitor.context["share_url"] == f"http://testserver{shared_url}"
    assert visitor.headers["X-Robots-Tag"] == "noindex"
    assert b"Amina" in visitor.content
    assert b"local-organiser" not in visitor.content
    assert b"Article 2" not in visitor.content
    assert b"Your role is organiser" in client.get(shared_url).content

    with pytest.raises(IntegrityError), transaction.atomic():
        WorkItem.objects.create(
            work_list=work_list, gap=GapItem.objects.get(run=run, rank=1)
        )


def test_join_is_explicit_idempotent_and_scoped_to_one_list(
    run: GapRun, organiser: User
) -> None:
    first = Client()
    first.force_login(organiser)
    shared_url = create_list(first, run)
    other_url = create_list(first, run)
    work_list = WorkList.objects.get(pk=first.get(shared_url).context["work_list"].pk)

    editor = User.objects.create(username="editor")
    client = Client(enforce_csrf_checks=True)
    client.force_login(editor)
    visitor = client.get(shared_url)
    assert b"Join as an editor" in visitor.content
    assert not work_list.editors.exists()
    assert client.post(shared_url).status_code == 403
    csrf = {"X-CSRFToken": client.cookies["csrftoken"].value}
    for _ in range(2):
        joined = client.post(shared_url, {"role": "organiser"}, headers=csrf)
        assert joined.headers["Location"] == shared_url
    assert list(work_list.editors.all()) == [editor]
    assert work_list.role_for(editor) == WorkListRole.EDITOR
    assert work_list.organiser == organiser
    assert b"Your role is editor" in client.get(shared_url).content
    assert client.get(other_url).context["role"] is None

    assert first.post(shared_url).status_code == 302
    assert list(work_list.editors.all()) == [editor]
    index = reverse("my-work-lists")
    assert len(first.get(index).context["page"]) == 2
    assert list(client.get(index).context["page"]) == [work_list]
    assert Client().get(index).context.get("page") is None


def test_create_and_join_require_a_session_and_csrf(
    run: GapRun, organiser: User
) -> None:
    create_url = reverse("work-list-create", args=[run.pk])
    client = Client()
    assert client.post(create_url, {"name": "Forged list"}).status_code == 403
    assert WorkList.objects.count() == 0
    owner = Client(enforce_csrf_checks=True)
    owner.force_login(organiser)
    owner.get(create_url)
    assert owner.post(create_url, {"name": "Group"}).status_code == 403
    made = owner.post(
        create_url,
        {"name": "Group"},
        headers={"X-CSRFToken": owner.cookies["csrftoken"].value},
    )
    assert made.status_code == 302
    assert client.post(made.headers["Location"]).status_code == 403
    assert WorkList.objects.count() == 1
    assert WorkItem.objects.count() == 3


@pytest.mark.parametrize(
    ("query", "name"),
    [
        ({"min_views": -1}, "Group"),
        ({"category": "Unmatched"}, "Group"),
        ({}, "  "),
        ({}, "x" * 121),
    ],
)
def test_invalid_inputs_never_create_empty_or_malformed_lists(
    run: GapRun, organiser: User, query: dict[str, str | int], name: str
) -> None:
    client = Client()
    client.force_login(organiser)
    url = reverse("work-list-create", args=[run.pk], query=query)
    assert client.post(url, {"name": name}).status_code == 400
    assert WorkList.objects.count() == 0
    assert WorkItem.objects.count() == 0


def test_only_completed_runs_can_be_used(run: GapRun, organiser: User) -> None:
    run.status = RunStatus.RUNNING
    run.save(update_fields=["status"])
    client = Client()
    client.force_login(organiser)
    url = reverse("work-list-create", args=[run.pk])
    assert client.get(url).status_code == 404
    assert client.post(url, {"name": "Group"}).status_code == 404
    assert client.get(reverse("work-list-detail", args=[uuid4()])).status_code == 404


def test_large_work_lists_keep_every_rank_across_batches_and_pages(
    run: GapRun, organiser: User
) -> None:
    GapItem.objects.bulk_create(
        [
            GapItem(run=run, page_id=rank, rank=rank, title=f"Article {rank}")
            for rank in range(4, 1002)
        ]
    )
    client = Client()
    client.force_login(organiser)
    shared_url = create_list(client, run)
    assert WorkItem.objects.count() == 1001
    first = client.get(shared_url)
    assert [item.gap.rank for item in first.context["page"]] == list(range(1, 51))
    last = client.get(shared_url, {"page": 21})
    assert [item.gap.rank for item in last.context["page"]] == [1001]
    assert last.context["share_url"] == f"http://testserver{shared_url}"


def test_work_list_creation_rolls_back_if_items_cannot_be_saved(
    run: GapRun, organiser: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    insert = WorkItem.objects.bulk_create

    def fail_after_insert(items: list[WorkItem]) -> None:
        insert(items)
        raise IntegrityError("Storage error")

    monkeypatch.setattr(WorkItem.objects, "bulk_create", fail_after_insert)
    client = Client()
    client.force_login(organiser)
    url = reverse("work-list-create", args=[run.pk])
    with pytest.raises(IntegrityError, match="Storage error"):
        client.post(url, {"name": "Group"})
    assert WorkList.objects.count() == 0
    assert WorkItem.objects.count() == 0
