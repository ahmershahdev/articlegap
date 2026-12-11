from hashlib import sha256
from itertools import batched

import django.db.models.deletion
from django.apps.registry import Apps
from django.db import migrations, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


def backfill(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    db = schema_editor.connection.alias
    runs = apps.get_model("gaps", "GapRun").objects.using(db).filter(status="completed")
    snapshots = apps.get_model("gaps", "Snapshot")
    for batch in batched(runs.iterator(chunk_size=500), 500):
        rows = []
        for run in batch:
            project = run.project.strip().replace(" ", "_")
            key = f"{project}\0{run.language.lower()}"
            rows.append(
                snapshots(
                    run_id=run.pk,
                    scope=sha256(key.encode()).hexdigest(),
                    requested_at=run.created_at,
                    gap_count=run.candidate_count,
                )
            )
        snapshots.objects.using(db).bulk_create(rows)


class Migration(migrations.Migration):
    dependencies = [
        ("gaps", "0007_rate_limit_run_creation"),
    ]

    operations = [
        migrations.CreateModel(
            name="Snapshot",
            fields=[
                (
                    "run",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        primary_key=True,
                        serialize=False,
                        to="gaps.gaprun",
                    ),
                ),
                ("scope", models.CharField(max_length=64)),
                ("requested_at", models.DateTimeField()),
                ("gap_count", models.PositiveIntegerField()),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["scope", "-requested_at"],
                        name="gap_snapshot_scope_date",
                    )
                ],
            },
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
