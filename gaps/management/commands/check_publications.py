from time import sleep

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import OperationalError, close_old_connections

from gaps.publications import detect_publications
from gaps.sources.mediawiki import MediaWikiClient, MediaWikiError
from gaps.sources.wikipedia import EnglishWikipedia

CHECK_INTERVAL = 60 * 60


class Command(BaseCommand):
    help = "Check pending work items for new target-language links."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--watch", action="store_true", help="Repeat each hour.")

    def handle(self, *args: object, **options: object) -> None:
        wikipedia = EnglishWikipedia(MediaWikiClient())
        try:
            while True:
                close_old_connections()
                try:
                    detected = detect_publications(wikipedia)
                    self.stdout.write(f"Marked {detected} work items as published.")
                except (MediaWikiError, OperationalError) as error:
                    message = f"Publication check stopped: {error}"
                    if not options["watch"]:
                        raise CommandError(message) from error
                    self.stderr.write(message)
                if not options["watch"]:
                    return
                sleep(CHECK_INTERVAL)
        except KeyboardInterrupt:
            return
