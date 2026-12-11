from typing import cast

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.urls import reverse

from gaps.ranking import DEFAULT_WEIGHTS, ScoreWeights
from gaps.runs import enqueue_run
from gaps.services import ranked_gaps_for
from gaps.sources.mediawiki import MediaWikiError
from gaps.sources.pageviews import PageviewsError
from gaps.sources.wp1 import WP1Error


class Command(BaseCommand):
    help = (
        "List the ranked article gaps in a WikiProject for a target Wikipedia language."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "project", help="WP1 project identifier, for example Pakistan."
        )
        parser.add_argument(
            "--lang", default="ur", help="Target Wikipedia language code (default: ur)."
        )
        parser.add_argument(
            "--background",
            action="store_true",
            help="Queue a run and print its results URL path.",
        )
        for name in ("importance", "quality", "pageviews"):
            default = getattr(DEFAULT_WEIGHTS, name)
            parser.add_argument(
                f"--{name}-weight",
                type=int,
                default=default,
                help=f"Maximum {name} score from 0 to 100 (default: {default}).",
            )

    def handle(self, *args: object, **options: object) -> None:
        project = cast(str, options["project"])
        language = cast(str, options["lang"])
        try:
            weights = ScoreWeights(
                importance=cast(int, options["importance_weight"]),
                quality=cast(int, options["quality_weight"]),
                pageviews=cast(int, options["pageviews_weight"]),
            )
            if options["background"]:
                run = enqueue_run(project, language, weights)
                url = reverse("gap-run", args=[run.url_key])
                self.stdout.write(f"Queued run {run.pk}. Open {url} to follow it.")
                return
            results = ranked_gaps_for(project, language, weights=weights)
        except (ValueError, WP1Error, MediaWikiError, PageviewsError) as error:
            raise CommandError(str(error)) from error

        self.stdout.write(
            "Rank\tArticle\tImportance\tQuality\tPageviews\tPageview coverage"
            "\tImportance score\tQuality score\tPageviews score\tScore"
        )
        for row in results:
            article = row.candidate
            parts = row.score_parts
            stats = row.pageviews
            count = "Skipped"
            coverage = "-"
            if stats is not None:
                count = (
                    "Unavailable"
                    if stats.total_views is None
                    else str(stats.total_views)
                )
                coverage = f"{stats.observed_days}/{stats.requested_days}"
            self.stdout.write(
                f"{row.rank}\t{article.title}\t{article.importance}\t{article.quality}\t{count}\t{coverage}"
                f"\t{parts.importance:.2f}\t{parts.quality:.2f}\t{parts.pageviews:.2f}\t{parts.total:.2f}"
            )
