from django.core.management.base import BaseCommand, CommandError

from gaps.models import WorkItem, WorkList
from gaps.progress_collection import collect_progress
from gaps.sources.mediawiki import MediaWikiError
from gaps.sources.progress import ProgressWikipedia


class Command(BaseCommand):
    help = "Collect word estimates for published work items."

    def handle(self, *args: object, **options: object) -> None:
        pending = WorkItem.objects.filter(
            publication_detected_at__isnull=False, progress_collected_at__isnull=True
        )
        lists = WorkList.objects.filter(
            pk__in=pending.values("work_list_id")
        ).select_related("run")
        collected = errors = 0
        for work_list in lists:
            try:
                collected += collect_progress(
                    work_list, ProgressWikipedia.for_language(work_list.run.language)
                )
            except MediaWikiError as error:
                self.stderr.write(f"Work list {work_list.pk}: {error}")
                errors += 1
        self.stdout.write(f"Collected word estimates for {collected} work items.")
        if errors:
            raise CommandError(
                f"Could not finish collecting progress for {errors} work lists."
            )
