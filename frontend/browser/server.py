import os
import sys
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

import django
from django.conf import settings
from django.core.management import call_command


def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.development"
    with TemporaryDirectory(prefix="articlegap-browser-") as directory:
        settings.DATABASES["default"]["NAME"] = str(Path(directory) / "test.sqlite3")
        django.setup()
        seed()
        call_command("runserver", "127.0.0.1:8768", use_reloader=False, verbosity=0)


def seed() -> None:
    from accounts.models import User
    from gaps.models import GapItem, GapRun, RunStatus, WorkItem, WorkList

    call_command("migrate", verbosity=0, interactive=False)
    run = GapRun.objects.create(
        id=UUID("42000000-0000-4000-8000-000000000001"),
        project="Semantic Web",
        language="ur",
        status=RunStatus.COMPLETED,
        importance_weight=50,
        quality_weight=30,
        pageviews_weight=20,
        window_start=date(2026, 11, 1),
        window_end=date(2026, 11, 30),
        candidate_count=51,
    )
    GapItem.objects.bulk_create(
        [
            GapItem(
                run=run,
                page_id=rank,
                rank=rank,
                title=f"Example article {rank}",
                importance="High",
                quality="Stub",
                total_views=0,
                importance_score=(52 - rank) / 2,
            )
            for rank in range(1, 52)
        ]
    )
    organiser = User.objects.create(
        username="example", wikimedia_username="Example editor"
    )
    work_list = WorkList.objects.create(
        pk=UUID("42000000-0000-4000-8000-000000000002"),
        run=run,
        name="Example work list",
        organiser=organiser,
    )
    WorkItem.objects.create(
        pk=1, work_list=work_list, gap=GapItem.objects.get(run=run, rank=1)
    )


if __name__ == "__main__":
    main()
