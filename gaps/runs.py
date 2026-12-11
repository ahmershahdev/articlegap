import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from urllib.request import Request
from uuid import UUID, uuid4

from django.db import OperationalError, transaction
from django.db.models import F, Q, QuerySet
from django.utils import timezone

from .discovery import GapCandidate
from .models import GapItem, GapItemCategory, GapRun, RunPhase, RunStatus, Snapshot
from .ranking import RankedGap, ScoreParts, ScoreWeights, rank_gaps
from .services import discover_project, pageview_window
from .sources.http import HTTPResponse, send
from .sources.mediawiki import QUERY_BATCH_SIZE, MediaWikiClient, MediaWikiError
from .sources.pageviews import (
    PageviewsClient,
    PageviewsError,
    PageviewsSource,
    PageviewStats,
)
from .sources.wikipedia import ArticleMetadata, EnglishWikipedia
from .sources.wp1 import WP1Error

LEASE_DURATION = timedelta(minutes=5)
logger = logging.getLogger(__name__)

TRANSITIONS = {
    "cancel": ((RunStatus.QUEUED, RunStatus.RUNNING), RunStatus.CANCELED),
    "retry": ((RunStatus.FAILED,), RunStatus.QUEUED),
    "resume": ((RunStatus.CANCELED,), RunStatus.QUEUED),
}


def enqueue_run(project: str, language: str, weights: ScoreWeights) -> GapRun:
    project = project.strip()
    language = language.strip()
    if language.isascii():
        language = language.lower()
    if not project or len(project) > 255:
        raise ValueError("Provide a WikiProject name up to 255 characters.")
    if not language or len(language) > 32:
        raise ValueError("Provide a target language code up to 32 characters.")
    start, end = pageview_window()
    return GapRun.objects.create(
        project=project,
        language=language,
        importance_weight=weights.importance,
        quality_weight=weights.quality,
        pageviews_weight=weights.pageviews,
        window_start=start,
        window_end=end,
    )


def change_run_status(run_id: UUID, action: str) -> bool:
    allowed, target = TRANSITIONS[action]
    return bool(
        GapRun.objects.filter(pk=run_id, status__in=allowed).update(
            status=target,
            queued_at=timezone.now(),
            lease_token=None,
            lease_expires_at=None,
            error="",
        )
    )


class ClaimLost(Exception):
    pass


@dataclass(frozen=True)
class RunClaim:
    run: GapRun
    token: UUID

    def owned(self) -> QuerySet[GapRun]:
        return GapRun.objects.filter(
            pk=self.run.pk,
            status=RunStatus.RUNNING,
            lease_token=self.token,
            lease_expires_at__gt=timezone.now(),
        )

    def renew(self) -> None:
        if not self.owned().update(lease_expires_at=timezone.now() + LEASE_DURATION):
            raise ClaimLost

    def set_phase(self, phase: RunPhase) -> None:
        if not self.owned().update(phase=phase):
            raise ClaimLost

    def finish(self, status: RunStatus, error: str = "") -> None:
        self.owned().update(
            status=status, error=error, lease_token=None, lease_expires_at=None
        )


def claim_next_run(*, run_id: UUID | None = None) -> RunClaim | None:
    while True:
        now = timezone.now()
        eligible = GapRun.objects.filter(
            Q(status=RunStatus.QUEUED)
            | Q(status=RunStatus.RUNNING, lease_expires_at__lte=now)
        )
        if run_id is not None:
            eligible = eligible.filter(pk=run_id)
        next_id = (
            eligible.order_by("queued_at", "pk").values_list("pk", flat=True).first()
        )
        if next_id is None:
            return None
        token = uuid4()
        updated = eligible.filter(pk=next_id).update(
            status=RunStatus.RUNNING,
            lease_token=token,
            lease_expires_at=now + LEASE_DURATION,
        )
        if updated:
            run = GapRun.objects.filter(pk=next_id, lease_token=token).first()
            if run is not None:
                return RunClaim(run, token)


def process_run(claim: RunClaim) -> None:
    # Fence every outbound request so a canceled or reclaimed worker stops before its next request.
    def transport(request: Request, timeout: float) -> HTTPResponse:
        claim.renew()
        return send(request, timeout)

    run = claim.run
    try:
        if run.phase == RunPhase.DISCOVERY:
            claim.renew()
            candidates = discover_project(
                run.project, run.language, transport=transport
            )
            _save_candidates(claim, candidates)
        _collect_metadata(claim, EnglishWikipedia(MediaWikiClient(transport=transport)))
        if run.pageviews_weight:
            _collect_views(claim, PageviewsClient(transport=transport))
        _publish(claim)
    except ClaimLost:
        return
    except (MediaWikiError, WP1Error, PageviewsError, ValueError) as error:
        claim.finish(RunStatus.FAILED, str(error)[:1000])
    except OperationalError:
        raise
    except Exception:
        logger.exception("Gap run %s failed", run.pk)
        claim.finish(
            RunStatus.FAILED, "The worker could not finish this run. Try again."
        )


@transaction.atomic
def _save_candidates(claim: RunClaim, candidates: list[GapCandidate]) -> None:
    claim.renew()
    GapItem.objects.bulk_create(
        [
            GapItem(
                run=claim.run,
                page_id=row.page_id,
                title=row.title,
                importance=row.importance,
                quality=row.quality,
            )
            for row in candidates
        ],
        batch_size=500,
    )
    phase = RunPhase.METADATA if candidates else RunPhase.RANKING
    GapRun.objects.filter(pk=claim.run.pk).update(
        phase=phase, candidate_count=len(candidates)
    )


def _collect_metadata(claim: RunClaim, source: EnglishWikipedia) -> None:
    pending = GapItem.objects.filter(run=claim.run, metadata_checked=False).order_by(
        "pk"
    )
    batch = list(pending[:QUERY_BATCH_SIZE])
    if batch:
        claim.set_phase(RunPhase.METADATA)
    while batch:
        metadata = source.article_metadata(item.page_id for item in batch)
        _save_metadata(claim, batch, metadata)
        batch = list(pending[:QUERY_BATCH_SIZE])


@transaction.atomic
def _save_metadata(
    claim: RunClaim, items: list[GapItem], metadata: dict[int, ArticleMetadata]
) -> None:
    claim.renew()
    categories: list[GapItemCategory] = []
    for item in items:
        result = metadata[item.page_id]
        item.metadata_checked = True
        item.length_bytes = result.length_bytes
        categories.extend(
            GapItemCategory(item=item, key=key) for key in result.categories
        )
    GapItem.objects.bulk_update(items, ("metadata_checked", "length_bytes"))
    GapItemCategory.objects.bulk_create(categories, batch_size=500)


def _collect_views(claim: RunClaim, source: PageviewsSource) -> None:
    run = claim.run
    pending = GapItem.objects.filter(run=run, observed_days__isnull=True).order_by("pk")
    batch = list(pending[:50])
    if batch:
        claim.set_phase(RunPhase.PAGEVIEWS)
    while batch:
        for item in batch:
            stats = source.get_views(item.title, run.window_start, run.window_end)
            _save_views(claim, item, stats)
        batch = list(pending[:50])


@transaction.atomic
def _save_views(claim: RunClaim, item: GapItem, stats: PageviewStats) -> None:
    claim.renew()
    saved = GapItem.objects.filter(pk=item.pk, observed_days__isnull=True).update(
        total_views=stats.total_views,
        observed_days=stats.observed_days,
    )
    if saved:
        GapRun.objects.filter(pk=claim.run.pk).update(
            pageviews_checked=F("pageviews_checked") + 1
        )


def _publish(claim: RunClaim) -> None:
    run = claim.run
    claim.renew()
    claim.set_phase(RunPhase.RANKING)
    items = {item.page_id: item for item in GapItem.objects.filter(run=run)}
    requested_days = (run.window_end - run.window_start).days + 1
    observations = {
        item.page_id: stats
        for item in items.values()
        if (stats := _observation(item, requested_days)) is not None
    }
    weights = ScoreWeights(
        run.importance_weight, run.quality_weight, run.pageviews_weight
    )
    for row in rank_gaps(
        (_candidate(item) for item in items.values()), observations, weights
    ):
        item = items[row.candidate.page_id]
        item.rank = row.rank
        item.importance_score = row.score_parts.importance
        item.quality_score = row.score_parts.quality
        item.pageviews_score = row.score_parts.pageviews

    with transaction.atomic():
        claim.renew()
        GapItem.objects.bulk_update(
            list(items.values()),
            ("rank", "importance_score", "quality_score", "pageviews_score"),
            batch_size=500,
        )
        GapRun.objects.filter(pk=run.pk).update(
            status=RunStatus.COMPLETED,
            lease_token=None,
            lease_expires_at=None,
        )
        Snapshot.objects.create(
            run=run,
            scope=Snapshot.scope_for(run.project, run.language),
            requested_at=run.created_at,
            gap_count=len(items),
        )


def saved_items(run: GapRun) -> QuerySet[GapItem]:
    return GapItem.objects.filter(run=run, rank__isnull=False).order_by("rank")


def saved_results(
    run: GapRun, *, items: QuerySet[GapItem] | None = None
) -> Iterator[RankedGap]:
    requested_days = (run.window_end - run.window_start).days + 1
    queryset = saved_items(run) if items is None else items
    for item in queryset.iterator(chunk_size=1000):
        assert item.rank is not None
        yield RankedGap(
            item.rank,
            _candidate(item),
            ScoreParts(item.importance_score, item.quality_score, item.pageviews_score),
            _observation(item, requested_days),
        )


def _candidate(item: GapItem) -> GapCandidate:
    return GapCandidate(
        item.page_id, item.title, item.importance, item.quality, item.length_bytes
    )


def _observation(item: GapItem, requested_days: int) -> PageviewStats | None:
    if item.observed_days is None:
        return None
    return PageviewStats(item.total_views, item.observed_days, requested_days)
