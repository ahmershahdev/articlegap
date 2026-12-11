from time import sleep

from django.core.management.base import BaseCommand, CommandParser
from django.db import OperationalError, close_old_connections

from gaps.runs import claim_next_run, process_run


class Command(BaseCommand):
    help = "Process queued or interrupted gap runs."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--once", action="store_true", help="Process at most one run and exit."
        )

    def handle(self, *args: object, **options: object) -> None:
        if options["once"]:
            if claim := claim_next_run():
                process_run(claim)
            return

        try:
            while True:
                close_old_connections()
                try:
                    claim = claim_next_run()
                    if claim is not None:
                        process_run(claim)
                        continue
                except OperationalError:
                    self.stderr.write(
                        "The run database is unavailable. Retrying shortly."
                    )
                sleep(2)
        except KeyboardInterrupt:
            return
