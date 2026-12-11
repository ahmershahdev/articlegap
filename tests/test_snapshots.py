from datetime import timedelta
from importlib import import_module

import pytest
from django.apps import apps
from django.db import connection
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from gaps.models import RunStatus, Snapshot
from gaps.ranking import DEFAULT_WEIGHTS
from gaps.runs import enqueue_run

pytestmark = pytest.mark.django_db


def test_backfill_records_completed_runs_for_their_original_scope() -> None:
    older = enqueue_run("Semantic_Web", "UR", DEFAULT_WEIGHTS)
    enqueue_run("Semantic Web", "ur", DEFAULT_WEIGHTS)
    older.status = RunStatus.COMPLETED
    older.candidate_count = 8
    older.save(update_fields=["status", "candidate_count"])

    migration = import_module("gaps.migrations.0008_gap_snapshots")
    migration.backfill(apps, connection.schema_editor())

    snapshot = Snapshot.objects.get()
    assert snapshot.run_id == older.pk
    assert snapshot.scope == Snapshot.scope_for("Semantic Web", "ur")
    assert snapshot.requested_at == older.created_at
    assert snapshot.gap_count == 8


def test_timeline_compares_project_and_language_without_listing_other_run_ids(
    client: Client,
) -> None:
    run = enqueue_run("Semantic Web", "ur", DEFAULT_WEIGHTS)
    older = enqueue_run("Semantic_Web", "ur", DEFAULT_WEIGHTS)
    french = enqueue_run("Semantic Web", "fr", DEFAULT_WEIGHTS)
    run.status = RunStatus.COMPLETED
    run.save(update_fields=["status"])
    now = timezone.now()
    for item, day, count in [
        (run, now, 5),
        (older, now - timedelta(days=1), 8),
        (french, now, 99),
    ]:
        Snapshot.objects.create(
            run=item,
            scope=Snapshot.scope_for(item.project, item.language),
            requested_at=day,
            gap_count=count,
        )

    history_url = reverse("gap-history", args=[run.url_key])
    response = client.get(history_url)
    assert response.status_code == 200
    assert response.headers["X-Robots-Tag"] == "noindex"
    assert response.context["delta"] == -3
    assert [row["gap_count"] for row in response.context["snapshots"]] == [5, 8]
    assert b"Change since the previous run: -3 gaps." in response.content
    assert str(older.pk).encode() not in response.content
    assert client.get(reverse("gap-history", args=[french.url_key])).status_code == 404
