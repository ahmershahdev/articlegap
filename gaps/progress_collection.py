from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import User

from .models import WorkContribution, WorkItem, WorkList
from .sources.progress import ProgressSource


def collect_progress(work_list: WorkList, source: ProgressSource) -> int:
    pending = work_list.items.filter(
        publication_detected_at__isnull=False, progress_collected_at__isnull=True
    )
    item_ids = list(pending.order_by("pk").values_list("pk", flat=True))
    if not item_ids:
        return 0
    members = dict(
        User.objects.filter(
            Q(organised_lists=work_list) | Q(joined_lists=work_list),
            wikimedia_id__isnull=False,
        )
        .values_list("wikimedia_id", "pk")
        .distinct()
    )
    accounts = {
        local_id: members[central_id]
        for central_id, local_id in source.local_accounts(
            central_id for central_id in members if central_id is not None
        ).items()
    }
    collected = 0
    for item_id in item_ids:
        item = pending.filter(pk=item_id).first()
        if item is not None:
            collected += _collect_item(item, work_list, source, accounts)
    return collected


def _collect_item(
    item: WorkItem,
    work_list: WorkList,
    source: ProgressSource,
    accounts: dict[int, int],
) -> bool:
    assert item.publication_detected_at is not None
    start, end = work_list.created_at, item.publication_detected_at
    revisions = source.revisions(item.published_title, start, end) if accounts else ()
    if revisions is None:
        return False

    counts: dict[int, int | None] = {}
    contributions: list[WorkContribution] = []
    for revision in revisions:
        editor_id = accounts.get(revision.local_user_id or 0)
        if editor_id is None or not start <= revision.edited_at <= end:
            continue
        for revision_id in (revision.id, revision.parent_id):
            if revision_id not in counts:
                counts[revision_id] = source.word_count(revision.page_id, revision_id)
        after, before = counts[revision.id], counts[revision.parent_id]
        if after is not None and before is not None and after > before:
            contributions.append(
                WorkContribution(
                    work_item=item,
                    editor_id=editor_id,
                    revision_id=revision.id,
                    edited_at=revision.edited_at,
                    words_added=after - before,
                )
            )

    with transaction.atomic():
        if not WorkItem.objects.filter(
            pk=item.pk, progress_collected_at__isnull=True
        ).update(progress_collected_at=timezone.now()):
            return False
        WorkContribution.objects.bulk_create(contributions, batch_size=1000)
    return True
