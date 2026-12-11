from uuid import uuid4

import pytest
from django.db import IntegrityError, transaction
from django.db.models import QuerySet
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
    create_url = reverse("work-list-create", args=[run.url_key], query=query)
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
    assert shared_url == reverse("work-list-detail", args=[work_list.url_key])
    assert (
        Client().get(reverse("work-list-detail", args=[work_list.pk])).status_code
        == 200
    )

    visitor = Client().get(shared_url)
    assert visitor.status_code == 200
    assert visitor.context["role"] is None
    assert [item.gap.rank for item in visitor.context["page"]] == [1, 3]
    assert visitor.context["share_url"] == f"http://testserver{shared_url}"
    assert visitor.headers["X-Robots-Tag"] == "noindex"
    assert b"<table data-codex-table>" in visitor.content
    item = work_list.items.get(gap__rank=1)
    assert f'id="work-item-{item.pk}"'.encode() in visitor.content
    assert (
        reverse("work-item-detail", args=[work_list.url_key, item.pk]).encode()
        in visitor.content
    )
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


@pytest.fixture
def work_item(run: GapRun, organiser: User) -> WorkItem:
    client = Client()
    client.force_login(organiser)
    create_list(client, run)
    return WorkItem.objects.get(gap__run=run, gap__rank=1)


def join_as_editor(work_list: WorkList, name: str) -> tuple[Client, User]:
    user = User.objects.create(username=name.lower(), wikimedia_username=name)
    client = Client()
    client.force_login(user)
    assert (
        client.post(reverse("work-list-detail", args=[work_list.pk])).status_code == 302
    )
    return client, user


def test_editor_claims_notes_and_releases_work_item(
    work_item: WorkItem, organiser: User
) -> None:
    work_list = work_item.work_list
    list_url = reverse("work-list-detail", args=[work_list.pk])
    item_url = reverse("work-item-detail", args=[work_list.url_key, work_item.pk])
    client, editor = join_as_editor(work_list, "Samira")
    assert item_url.encode() in client.get(list_url).content
    assert b"Claim item" in client.get(item_url).content
    assert work_item.claimed_by is None

    response = client.post(item_url, {"action": "claim", "revision": 0})
    assert response.headers["Location"] == item_url
    work_item.refresh_from_db()
    assert work_item.claimed_by == editor
    assert b"Claimed by Samira" in Client().get(list_url).content
    assert b"Release item" in client.get(item_url).content

    note = "Check sources.\n<script>draft</script>"
    assert (
        client.post(
            item_url, {"action": "note", "revision": 1, "note": note}
        ).status_code
        == 302
    )
    visitor = Client().get(item_url)
    assert b"Check sources." in visitor.content
    assert b"&lt;script&gt;draft&lt;/script&gt;" in visitor.content
    assert b"<script>draft</script>" not in visitor.content
    assert b"Save note" not in visitor.content

    assert (
        client.post(item_url, {"action": "release", "revision": 2}).status_code == 302
    )
    work_item.refresh_from_db()
    assert work_item.claimed_by is None
    assert work_item.note == note
    assert b"Available" in Client().get(list_url).content

    owner = Client()
    owner.force_login(organiser)
    assert owner.post(item_url, {"action": "claim", "revision": 3}).status_code == 302
    assert (
        owner.post(item_url, {"action": "note", "revision": 4, "note": ""}).status_code
        == 302
    )
    work_item.refresh_from_db()
    assert work_item.claimed_by == organiser
    assert work_item.note == ""


def test_work_item_actions_are_scoped_to_the_list_and_claimant(
    work_item: WorkItem, organiser: User, run: GapRun
) -> None:
    work_list = work_item.work_list
    item_url = reverse("work-item-detail", args=[work_list.pk, work_item.pk])
    holder, editor = join_as_editor(work_list, "Samira")
    claim = {"action": "claim", "revision": 0}

    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(organiser)
    csrf_client.get(item_url)
    assert csrf_client.post(item_url, claim).status_code == 403

    owner = Client()
    owner.force_login(organiser)
    other_list_url = create_list(owner, run)
    other_list = owner.get(other_list_url).context["work_list"]
    forged_url = reverse("work-item-detail", args=[other_list.pk, work_item.pk])
    assert holder.post(forged_url, claim).status_code == 404
    assert Client().post(item_url, claim).status_code == 403

    visitor = Client()
    visitor.force_login(User.objects.create(username="visitor"))
    assert b"Join the work list" in visitor.get(item_url).content
    assert visitor.post(item_url, claim).status_code == 403
    assert holder.post(item_url, claim).status_code == 302

    peer, _ = join_as_editor(work_list, "Yasir")
    assert peer.post(item_url, {"action": "claim", "revision": 1}).status_code == 409
    for client in (peer, owner):
        assert (
            client.post(item_url, {"action": "release", "revision": 1}).status_code
            == 409
        )
        assert (
            client.post(
                item_url,
                {"action": "note", "revision": 1, "note": "Overwritten"},
            ).status_code
            == 409
        )
    work_item.refresh_from_db()
    assert work_item.claimed_by == editor
    assert work_item.note == ""
    assert work_item.revision == 1


def test_note_validation_and_stale_actions_preserve_the_current_item(
    work_item: WorkItem,
) -> None:
    client, editor = join_as_editor(work_item.work_list, "Samira")
    url = reverse("work-item-detail", args=[work_item.work_list_id, work_item.pk])
    assert client.post(url, {"action": "claim", "revision": 0}).status_code == 302
    assert client.post(url, {"action": "delete", "revision": 1}).status_code == 400
    assert client.post(url, {"action": "release", "revision": -1}).status_code == 400
    oversized = client.post(url, {"action": "note", "revision": 1, "note": "x" * 1001})
    assert oversized.status_code == 400
    assert b"at most 1000 characters" in oversized.content
    assert client.post(url, {"action": "release", "revision": 1}).status_code == 302
    assert client.post(url, {"action": "claim", "revision": 2}).status_code == 302
    current = {"action": "note", "revision": 3, "note": "Current note"}
    assert client.post(url, current).status_code == 302
    assert client.post(url, {"action": "release", "revision": 1}).status_code == 409
    stale = client.post(url, {"action": "note", "revision": 3, "note": "Old draft"})
    assert stale.status_code == 409
    assert b"Old draft" in stale.content
    assert b"Current note" in stale.content
    work_item.refresh_from_db()
    assert work_item.claimed_by == editor
    assert work_item.note == "Current note"
    assert work_item.revision == 4


def test_overlapping_claims_have_one_winner(
    work_item: WorkItem, monkeypatch: pytest.MonkeyPatch
) -> None:
    work_list = work_item.work_list
    item_url = reverse("work-item-detail", args=[work_list.pk, work_item.pk])
    first, _ = join_as_editor(work_list, "Samira")
    second, winner = join_as_editor(work_list, "Yasir")
    both_claims = {"action": "claim", "revision": 0}
    update = QuerySet.update
    competing_status = None

    def interleave_update(queryset: QuerySet[WorkItem], **changes: object) -> int:
        nonlocal competing_status
        if queryset.model is WorkItem and competing_status is None:
            monkeypatch.setattr(QuerySet, "update", update)
            competing_status = second.post(item_url, both_claims).status_code
        return update(queryset, **changes)

    monkeypatch.setattr(QuerySet, "update", interleave_update)
    first_result = first.post(item_url, both_claims)
    assert competing_status == 302
    assert first_result.status_code == 409
    assert b"Claimed by Yasir" in first_result.content
    work_item.refresh_from_db()
    assert work_item.claimed_by == winner
    assert work_item.revision == 1
