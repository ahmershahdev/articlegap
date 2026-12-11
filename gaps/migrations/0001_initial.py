import uuid

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="GapRun",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("project", models.CharField(max_length=255)),
                ("language", models.CharField(max_length=32)),
                ("importance_weight", models.PositiveSmallIntegerField()),
                ("quality_weight", models.PositiveSmallIntegerField()),
                ("pageviews_weight", models.PositiveSmallIntegerField()),
                ("window_start", models.DateField()),
                ("window_end", models.DateField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("queued_at", models.DateTimeField(default=django.utils.timezone.now)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("queued", "Queued"),
                            ("running", "Running"),
                            ("completed", "Completed"),
                            ("failed", "Failed"),
                            ("canceled", "Canceled"),
                        ],
                        default="queued",
                        max_length=12,
                    ),
                ),
                (
                    "phase",
                    models.CharField(
                        choices=[
                            ("discovery", "Finding gaps"),
                            ("pageviews", "Checking pageviews"),
                            ("ranking", "Ranking gaps"),
                        ],
                        default="discovery",
                        max_length=12,
                    ),
                ),
                ("candidate_count", models.PositiveIntegerField(default=0)),
                ("pageviews_checked", models.PositiveIntegerField(default=0)),
                ("lease_token", models.UUIDField(null=True)),
                ("lease_expires_at", models.DateTimeField(null=True)),
                ("error", models.TextField(blank=True)),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["status", "queued_at"],
                        name="gaps_gaprun_status_b77601_idx",
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="GapItem",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("page_id", models.PositiveBigIntegerField()),
                ("title", models.CharField(max_length=255)),
                ("importance", models.CharField(max_length=255)),
                ("quality", models.CharField(max_length=255)),
                ("total_views", models.PositiveBigIntegerField(null=True)),
                ("observed_days", models.PositiveSmallIntegerField(null=True)),
                ("rank", models.PositiveIntegerField(null=True)),
                (
                    "importance_score",
                    models.DecimalField(decimal_places=2, default=0, max_digits=5),
                ),
                (
                    "quality_score",
                    models.DecimalField(decimal_places=2, default=0, max_digits=5),
                ),
                (
                    "pageviews_score",
                    models.DecimalField(decimal_places=2, default=0, max_digits=5),
                ),
                (
                    "run",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, to="gaps.gaprun"
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("run", "page_id"), name="gap_item_unique_page"
                    ),
                    models.UniqueConstraint(
                        fields=("run", "rank"), name="gap_item_unique_rank"
                    ),
                ],
            },
        ),
    ]
