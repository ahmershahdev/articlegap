from hashlib import sha256
from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from accounts.models import User

from .paths import record_key
from .sources.wp1 import project_identifier


class RunStatus(models.TextChoices):
    QUEUED = "queued", _("Queued")
    RUNNING = "running", _("Running")
    COMPLETED = "completed", _("Completed")
    FAILED = "failed", _("Failed")
    CANCELED = "canceled", _("Canceled")


class RunPhase(models.TextChoices):
    DISCOVERY = "discovery", _("Finding gaps")
    METADATA = "metadata", _("Loading article metadata")
    PAGEVIEWS = "pageviews", _("Checking pageviews")
    RANKING = "ranking", _("Ranking gaps")


class GapRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    project = models.CharField(max_length=255)
    language = models.CharField(max_length=32)
    importance_weight = models.PositiveSmallIntegerField()
    quality_weight = models.PositiveSmallIntegerField()
    pageviews_weight = models.PositiveSmallIntegerField()
    window_start = models.DateField()
    window_end = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    queued_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(
        max_length=12, choices=RunStatus, default=RunStatus.QUEUED
    )
    phase = models.CharField(
        max_length=12, choices=RunPhase, default=RunPhase.DISCOVERY
    )
    candidate_count = models.PositiveIntegerField(default=0)
    pageviews_checked = models.PositiveIntegerField(default=0)
    lease_token = models.UUIDField(null=True)
    lease_expires_at = models.DateTimeField(null=True)
    error = models.TextField(blank=True)

    @property
    def url_key(self) -> str:
        return record_key(self.project, self.pk)

    class Meta:
        indexes = [models.Index(fields=("status", "queued_at"))]


class Snapshot(models.Model):
    run = models.OneToOneField(GapRun, primary_key=True, on_delete=models.CASCADE)
    scope = models.CharField(max_length=64)
    requested_at = models.DateTimeField()
    gap_count = models.PositiveIntegerField()

    @staticmethod
    def scope_for(project: str, language: str) -> str:
        key = f"{project_identifier(project)}\0{language.lower()}"
        return sha256(key.encode()).hexdigest()

    class Meta:
        indexes = [
            models.Index(
                fields=("scope", "-requested_at"), name="gap_snapshot_scope_date"
            )
        ]


class RunCreationQuota(models.Model):
    actor = models.CharField(max_length=64)
    window_start = models.PositiveBigIntegerField(db_index=True)
    used = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("actor", "window_start"), name="run_creation_quota_actor_window"
            )
        ]


class GapItem(models.Model):
    run = models.ForeignKey(GapRun, on_delete=models.CASCADE)
    page_id = models.PositiveBigIntegerField()
    title = models.CharField(max_length=255)
    importance = models.CharField(max_length=255)
    quality = models.CharField(max_length=255)
    length_bytes = models.PositiveIntegerField(null=True)
    metadata_checked = models.BooleanField(default=False)
    total_views = models.PositiveBigIntegerField(null=True)
    observed_days = models.PositiveSmallIntegerField(null=True)
    rank = models.PositiveIntegerField(null=True)
    importance_score = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    quality_score = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    pageviews_score = models.DecimalField(max_digits=5, decimal_places=2, default=0)

    class Meta:
        indexes = [models.Index(fields=("run", "metadata_checked"))]
        constraints = [
            models.UniqueConstraint(
                fields=("run", "page_id"), name="gap_item_unique_page"
            ),
            models.UniqueConstraint(
                fields=("run", "rank"), name="gap_item_unique_rank"
            ),
        ]


class GapItemCategory(models.Model):
    item = models.ForeignKey(
        GapItem, on_delete=models.CASCADE, related_name="categories"
    )
    key = models.CharField(max_length=512, db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("item", "key"), name="gap_item_unique_category"
            )
        ]


class WorkListRole(models.TextChoices):
    ORGANISER = "organiser", _("Organiser")
    EDITOR = "editor", _("Editor")


class WorkList(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    run = models.ForeignKey(GapRun, on_delete=models.PROTECT)
    name = models.CharField(max_length=120)
    organiser = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="organised_lists",
    )
    editors = models.ManyToManyField(
        settings.AUTH_USER_MODEL, related_name="joined_lists", blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def url_key(self) -> str:
        return record_key(self.name, self.pk)

    def role_for(self, user: User) -> WorkListRole | None:
        if user.pk == self.organiser_id:
            return WorkListRole.ORGANISER
        if self.editors.filter(pk=user.pk).exists():
            return WorkListRole.EDITOR
        return None


class WorkItem(models.Model):
    work_list = models.ForeignKey(
        WorkList, on_delete=models.CASCADE, related_name="items"
    )
    gap = models.ForeignKey(GapItem, on_delete=models.PROTECT)
    claimed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="claimed_work_items",
    )
    note = models.CharField(max_length=1000, blank=True)
    revision = models.PositiveBigIntegerField(default=0)
    publication_detected_at = models.DateTimeField(null=True, blank=True)
    published_title = models.TextField(blank=True)
    progress_collected_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("work_list", "gap"), name="work_item_unique_gap"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(publication_detected_at__isnull=True, published_title="")
                    | (
                        models.Q(publication_detected_at__isnull=False)
                        & ~models.Q(published_title="")
                    )
                ),
                name="work_item_publication_details",
            ),
        ]


class WorkClaim(models.Model):
    work_item = models.ForeignKey(
        WorkItem, on_delete=models.CASCADE, related_name="claims"
    )
    editor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True
    )
    created_at = models.DateTimeField(auto_now_add=True)


class WorkContribution(models.Model):
    work_item = models.ForeignKey(
        WorkItem, on_delete=models.CASCADE, related_name="contributions"
    )
    editor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True
    )
    revision_id = models.PositiveBigIntegerField()
    edited_at = models.DateTimeField()
    words_added = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("work_item", "revision_id"),
                name="work_contribution_unique_revision",
            ),
        ]
