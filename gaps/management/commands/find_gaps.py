from typing import cast

from django.core.management.base import BaseCommand, CommandError, CommandParser

from gaps.services import ranked_gaps_for
from gaps.sources.mediawiki import MediaWikiError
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

    def handle(self, *args: object, **options: object) -> None:
        project = cast(str, options["project"])
        language = cast(str, options["lang"])
        try:
            results = ranked_gaps_for(project, language)
        except (ValueError, WP1Error, MediaWikiError) as error:
            raise CommandError(str(error)) from error

        self.stdout.write("Rank\tArticle\tImportance\tQuality")
        for row in results:
            article = row.candidate
            self.stdout.write(
                f"{row.rank}\t{article.title}\t{article.importance}\t{article.quality}"
            )
