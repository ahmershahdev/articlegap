from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncWeek
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_safe

from .models import WorkClaim, WorkContribution, WorkList


@dataclass
class Counts:
    active: int = 0
    claims: int = 0
    published: int = 0
    words: int = 0

    def add(self, other: Counts) -> None:
        self.active += other.active
        self.claims += other.claims
        self.published += other.published
        self.words += other.words


@dataclass
class EditorActivity:
    name: str
    counts: Counts


@dataclass
class WeeklyActivity:
    start: date
    counts: Counts
    editors: list[EditorActivity]


def _activity(
    work_list: WorkList,
) -> tuple[list[EditorActivity], list[WeeklyActivity], int]:
    active_claims = (
        work_list.items.filter(
            claimed_by__isnull=False, publication_detected_at__isnull=True
        )
        .values_list("claimed_by_id", "claimed_by__wikimedia_username")
        .annotate(total=Count("pk"))
    )
    claims = (
        WorkClaim.objects.filter(work_item__work_list=work_list)
        .annotate(week=TruncWeek("created_at", tzinfo=UTC))
        .values_list("week", "editor_id", "editor__wikimedia_username")
        .annotate(total=Count("pk"))
    )
    publications = (
        work_list.items.filter(publication_detected_at__isnull=False)
        .annotate(week=TruncWeek("publication_detected_at", tzinfo=UTC))
        .values_list("week", "claimed_by_id", "claimed_by__wikimedia_username")
        .annotate(total=Count("pk"))
    )
    contributions = (
        WorkContribution.objects.filter(work_item__work_list=work_list)
        .annotate(week=TruncWeek("edited_at", tzinfo=UTC))
        .values_list("week", "editor_id", "editor__wikimedia_username")
        .annotate(total=Sum("words_added", default=0))
    )
    editors: dict[int | None, EditorActivity] = {}
    weeks: dict[date, dict[int | None, EditorActivity]] = {}

    def record(
        week: datetime, editor_id: int | None, username: str | None, counts: Counts
    ) -> None:
        name = username or (
            _("Unassigned") if editor_id is None else _("ArticleGap editor")
        )
        overall = editors.setdefault(editor_id, EditorActivity(name, Counts()))
        overall.counts.add(counts)
        weekly = weeks.setdefault(week.date(), {})
        weekly.setdefault(editor_id, EditorActivity(name, Counts())).counts.add(counts)

    for editor_id, username, total in active_claims:
        name = username or _("ArticleGap editor")
        editors[editor_id] = EditorActivity(name, Counts(active=total))

    for week, editor_id, name, total in claims:
        record(week, editor_id, name, Counts(claims=total))
    for week, editor_id, name, total in publications:
        record(week, editor_id, name, Counts(published=total))
    for week, editor_id, name, total in contributions:
        record(week, editor_id, name, Counts(words=total))

    def ordered(rows: dict[int | None, EditorActivity]) -> list[EditorActivity]:
        return sorted(
            rows.values(),
            key=lambda row: (row.name == _("Unassigned"), row.name.casefold()),
        )

    weekly_activity = []
    for start, rows in sorted(weeks.items(), reverse=True):
        counts = Counts()
        for editor in rows.values():
            counts.add(editor.counts)
        weekly_activity.append(WeeklyActivity(start, counts, ordered(rows)))
    return (
        ordered(editors),
        weekly_activity,
        sum(row.counts.words for row in editors.values()),
    )


@require_safe
def work_list_progress(request: HttpRequest, list_id: UUID) -> HttpResponse:
    work_list = get_object_or_404(WorkList, pk=list_id)
    summary = work_list.items.aggregate(
        total=Count("pk"),
        claimed=Count(
            "pk",
            filter=Q(claimed_by__isnull=False, publication_detected_at__isnull=True),
        ),
        published=Count("publication_detected_at"),
        collected=Count("progress_collected_at"),
    )
    editors, weeks, words = _activity(work_list)
    response = render(
        request,
        "gaps/work_list_progress.html",
        {
            "work_list": work_list,
            "summary": summary,
            "editors": editors,
            "weeks": weeks,
            "words": words,
        },
    )
    response["X-Robots-Tag"] = "noindex"
    response["Referrer-Policy"] = "same-origin"
    return response
