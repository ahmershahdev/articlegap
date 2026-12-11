import os
import sys
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import django
from django.db import connections


def main() -> None:
    if os.environ.get("ARTICLEGAP_BROWSER_DATABASE") != "mariadb":
        raise SystemExit("Run this verification inside the dedicated Compose fixture.")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    django.setup()

    from accounts.models import User
    from gaps.discovery import GapCandidate
    from gaps.models import RunStatus, Snapshot, WorkItem, WorkList
    from gaps.publications import detect_publications
    from gaps.ranking import ScoreWeights
    from gaps.runs import claim_next_run, enqueue_run, process_run, saved_items
    from gaps.sources.wikipedia import ArticleMetadata

    article = GapCandidate(90001, "Offline verification article", "High", "Stub")

    class FixtureWikipedia:
        def article_metadata(
            self, page_ids: Iterable[int]
        ) -> dict[int, ArticleMetadata]:
            assert list(page_ids) == [article.page_id]
            return {article.page_id: ArticleMetadata(1_024, frozenset())}

        def publication_links(
            self, page_ids: list[int], language: str
        ) -> dict[int, str]:
            if article.page_id in page_ids and language == "ur":
                return {article.page_id: "Fixture publication"}
            return {}

    wikipedia = FixtureWikipedia()
    run = enqueue_run("Offline verification", "ur", ScoreWeights(pageviews=0))

    def try_claim():
        try:
            return claim_next_run(run_id=run.pk)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(try_claim) for _ in range(2)]
        claims = [claim for attempt in attempts if (claim := attempt.result())]
    assert len(claims) == 1
    claim = claims[0]
    with (
        patch("gaps.runs.discover_project", return_value=[article]),
        patch("gaps.runs.EnglishWikipedia", return_value=wikipedia),
    ):
        process_run(claim)
    run.refresh_from_db()
    assert run.status == RunStatus.COMPLETED
    assert Snapshot.objects.get(run=run).gap_count == 1

    gap = saved_items(run).get()
    assert gap.rank == 1 and gap.length_bytes == 1_024
    work_list = WorkList.objects.create(
        name="Offline verification",
        organiser=User.objects.get(username="example"),
        run=run,
    )
    item = WorkItem.objects.create(work_list=work_list, gap=gap)
    assert detect_publications(wikipedia) == 1
    assert detect_publications(wikipedia) == 0
    item.refresh_from_db()
    assert item.published_title == "Fixture publication"
    assert item.publication_detected_at is not None
    print("MariaDB worker smoke passed: lease race, ranking, snapshot and publication.")


if __name__ == "__main__":
    main()
