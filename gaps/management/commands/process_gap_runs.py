from time import monotonic, sleep

from django.core.management.base import BaseCommand, CommandParser
from django.db import OperationalError, close_old_connections

from gaps.run_creation import WINDOW_SECONDS, prune_run_creation_quotas
from gaps.runs import claim_next_run, process_run


class Command(BaseCommand):
    help = "Process queued or interrupted gap runs."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--once", action="store_true", help="Process at most one run and exit."
        )

    def handle(self, *args: object, **options: object) -> None:
        if options["once"]:
            prune_run_creation_quotas()
            if claim := claim_next_run():
                process_run(claim)
            return

        next_prune = 0.0
        try:
            while True:
                close_old_connections()
                try:
                    if monotonic() >= next_prune:
                        prune_run_creation_quotas()
                        next_prune = monotonic() + WINDOW_SECONDS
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
