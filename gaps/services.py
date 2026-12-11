from .discovery import find_gaps
from .ranking import RankedGap, rank_gaps
from .sources.mediawiki import MediaWikiClient
from .sources.wikipedia import EnglishWikipedia
from .sources.wp1 import WP1Client


def ranked_gaps_for(project: str, language: str) -> list[RankedGap]:
    candidates = find_gaps(
        project,
        language,
        assessments=WP1Client(),
        wikipedia=EnglishWikipedia(MediaWikiClient()),
    )
    return rank_gaps(candidates)
