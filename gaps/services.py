from datetime import UTC, date, datetime, timedelta

from .discovery import GapCandidate, find_gaps
from .ranking import DEFAULT_WEIGHTS, RankedGap, ScoreWeights, rank_gaps
from .sources.http import HTTPTransport, send
from .sources.mediawiki import MediaWikiClient
from .sources.pageviews import PageviewsClient, PageviewsSource, PageviewStats
from .sources.wikipedia import EnglishWikipedia
from .sources.wp1 import WP1Client


def discover_project(
    project: str, language: str, *, transport: HTTPTransport = send
) -> list[GapCandidate]:
    return find_gaps(
        project,
        language,
        assessments=WP1Client(transport=transport),
        wikipedia=EnglishWikipedia(MediaWikiClient(transport=transport)),
    )


def pageview_window() -> tuple[date, date]:
    end = datetime.now(UTC).date() - timedelta(days=2)
    return end - timedelta(days=29), end


def ranked_gaps_for(
    project: str, language: str, *, weights: ScoreWeights = DEFAULT_WEIGHTS
) -> list[RankedGap]:
    candidates = discover_project(project, language)
    views: dict[int, PageviewStats] = {}
    if candidates and weights.pageviews:
        source: PageviewsSource = PageviewsClient()
        start, end = pageview_window()
        for candidate in candidates:
            views[candidate.page_id] = source.get_views(candidate.title, start, end)
    return rank_gaps(candidates, views, weights)
