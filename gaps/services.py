from datetime import UTC, datetime, timedelta

from .discovery import find_gaps
from .ranking import DEFAULT_WEIGHTS, RankedGap, ScoreWeights, rank_gaps
from .sources.mediawiki import MediaWikiClient
from .sources.pageviews import PageviewsClient, PageviewsSource, PageviewStats
from .sources.wikipedia import EnglishWikipedia
from .sources.wp1 import WP1Client


def ranked_gaps_for(
    project: str, language: str, *, weights: ScoreWeights = DEFAULT_WEIGHTS
) -> list[RankedGap]:
    candidates = find_gaps(
        project,
        language,
        assessments=WP1Client(),
        wikipedia=EnglishWikipedia(MediaWikiClient()),
    )
    views: dict[int, PageviewStats] = {}
    if candidates and weights.pageviews:
        source: PageviewsSource = PageviewsClient()
        end = datetime.now(UTC).date() - timedelta(days=2)
        start = end - timedelta(days=29)
        for candidate in candidates:
            views[candidate.page_id] = source.get_views(candidate.title, start, end)
    return rank_gaps(candidates, views, weights)
