from collections.abc import Callable, Iterable, Iterator
from typing import NamedTuple
from uuid import UUID

from django.http import HttpRequest, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_safe

from .exports import csv_table
from .models import WorkItem, WorkList

TASKS = (
    (
        "lead",
        _(
            "Draft a short lead paragraph in the target language and cite reliable sources."
        ),
    ),
    (
        "infobox",
        _("Choose a suitable infobox and gather sourced values for its key fields."),
    ),
)


class MicroTask(NamedTuple):
    rank: int | None
    english_title: str
    english_article_url: str
    target_language: str
    work_item_url: str
    work_item_status: str
    task_type: str
    instruction: str


def _task_rows(
    items: Iterable[WorkItem],
    list_key: str,
    language: str,
    absolute_url: Callable[[str], str],
) -> Iterator[MicroTask]:
    for item in items:
        work_item_url = absolute_url(
            reverse("work-item-detail", args=[list_key, item.pk])
        )
        status = "claimed" if item.claimed_by_id is not None else "available"
        for task_type, instruction in TASKS:
            yield MicroTask(
                item.gap.rank,
                item.gap.title,
                f"https://en.wikipedia.org/?curid={item.gap.page_id}",
                language,
                work_item_url,
                status,
                task_type,
                str(instruction),
            )


@require_safe
def work_list_micro_tasks(request: HttpRequest, list_id: UUID) -> StreamingHttpResponse:
    work_list = get_object_or_404(WorkList.objects.select_related("run"), pk=list_id)
    items = (
        work_list.items.filter(publication_detected_at__isnull=True)
        .select_related("gap")
        .order_by("gap__rank", "pk")
    )
    tasks = _task_rows(
        items.iterator(chunk_size=1000),
        work_list.url_key,
        work_list.run.language,
        request.build_absolute_uri,
    )
    return StreamingHttpResponse(
        csv_table(MicroTask._fields, tasks),
        content_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="articlegap-{list_id}-micro-tasks.csv"',
            "X-Robots-Tag": "noindex",
            "Referrer-Policy": "same-origin",
        },
    )
