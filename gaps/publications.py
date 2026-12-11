from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import GapItem, WorkItem, WorkList
from .sources.mediawiki import QUERY_BATCH_SIZE
from .sources.wikipedia import PublicationSource


def detect_publications(wikipedia: PublicationSource) -> int:
    pending = WorkItem.objects.filter(publication_detected_at__isnull=True)
    languages = list(
        pending.order_by("work_list__run__language")
        .values_list("work_list__run__language", flat=True)
        .distinct()
    )
    detected = 0
    for language in languages:
        articles = pending.filter(work_list__run__language=language)
        last_page_id = 0
        while page_ids := list(
            articles.filter(gap__page_id__gt=last_page_id)
            .order_by("gap__page_id")
            .values_list("gap__page_id", flat=True)
            .distinct()[:QUERY_BATCH_SIZE]
        ):
            links = wikipedia.publication_links(page_ids, language)
            detected += _record_publications(language, links)
            last_page_id = page_ids[-1]
    return detected


@transaction.atomic
def _record_publications(language: str, links: dict[int, str]) -> int:
    detected_at = timezone.now()
    pending = WorkItem.objects.filter(
        publication_detected_at__isnull=True,
        work_list_id__in=WorkList.objects.filter(run__language=language).values("pk"),
    )
    return sum(
        pending.filter(
            gap_id__in=GapItem.objects.filter(page_id=page_id).values("pk")
        ).update(
            publication_detected_at=detected_at,
            published_title=title,
            revision=F("revision") + 1,
        )
        for page_id, title in links.items()
    )
