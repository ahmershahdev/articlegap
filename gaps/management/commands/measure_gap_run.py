import json
from time import perf_counter
from typing import cast

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction
from django.test import RequestFactory
from django.urls import reverse

from gaps.models import RunStatus
from gaps.ranking import DEFAULT_WEIGHTS
from gaps.runs import claim_next_run, enqueue_run, process_run
from gaps.sources.http import count_requests
from gaps.views import gap_run

REQUEST_INTERVAL_SECONDS = 0.35


class Command(BaseCommand):
    help = "Measure one full gap run and reopen its saved results."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("project", help="WP1 project identifier.")
        parser.add_argument(
            "--lang", default="ur", help="Target Wikipedia language code (default: ur)."
        )

    def handle(self, *args: object, **options: object) -> None:
        project = cast(str, options["project"])
        language = cast(str, options["lang"])
        with transaction.atomic():
            try:
                run = enqueue_run(project, language, DEFAULT_WEIGHTS)
            except ValueError as error:
                raise CommandError(str(error)) from error
            claim = claim_next_run(run_id=run.pk)
            if claim is None:
                raise CommandError("Could not claim the measurement run.")

        self.stderr.write(f"Measuring {run.project} → {run.language}, run {run.pk}.")
        start = perf_counter()
        with count_requests(minimum_interval=REQUEST_INTERVAL_SECONDS) as run_requests:
            process_run(claim)
        run_seconds = perf_counter() - start
        run.refresh_from_db()
        if run.status != RunStatus.COMPLETED:
            raise CommandError(
                f"Run {run.pk} ended as {run.status} after {run_seconds:.2f} seconds and {run_requests.total()} requests. {run.error}"
            )

        request = RequestFactory().get(reverse("gap-run", args=[run.pk]))
        start = perf_counter()
        with count_requests() as reopen_requests:
            page = gap_run(request, run.pk)
        reopen_seconds = perf_counter() - start
        if page.status_code != 200:
            raise CommandError(f"Saved run {run.pk} returned HTTP {page.status_code}.")

        self.stdout.write(
            json.dumps(
                {
                    "run_id": str(run.pk),
                    "project": run.project,
                    "language": run.language,
                    "window_start": run.window_start.isoformat(),
                    "window_end": run.window_end.isoformat(),
                    "weights": {
                        "importance": run.importance_weight,
                        "quality": run.quality_weight,
                        "pageviews": run.pageviews_weight,
                    },
                    "gap_count": run.candidate_count,
                    "pageviews_checked": run.pageviews_checked,
                    "run": {
                        "seconds": round(run_seconds, 3),
                        "requests": run_requests.total(),
                        "by_host": dict(run_requests),
                    },
                    "reopen": {
                        "seconds": round(reopen_seconds, 3),
                        "requests": reopen_requests.total(),
                        "by_host": dict(reopen_requests),
                    },
                },
                indent=2,
            )
        )
