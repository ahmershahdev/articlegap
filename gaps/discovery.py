from dataclasses import dataclass

from .sources.wikipedia import ArticleSource
from .sources.wp1 import Assessment, AssessmentSource


@dataclass(frozen=True)
class GapCandidate:
    page_id: int
    title: str
    importance: str
    quality: str
    length_bytes: int | None = None


def find_gaps(
    project: str,
    language: str,
    *,
    assessments: AssessmentSource,
    wikipedia: ArticleSource,
) -> list[GapCandidate]:
    target = wikipedia.target_language(language)
    ratings: dict[str, Assessment] = {}
    for assessment in assessments.iter_assessments(project):
        ratings.setdefault(assessment.title, assessment)
    if not ratings:
        return []

    articles = wikipedia.lookup(ratings, target)
    gaps: dict[int, GapCandidate] = {}
    for title, rating in ratings.items():
        article = articles[title]
        if article is None or article.is_disambiguation or article.has_target_link:
            continue
        if title == article.title or article.page_id not in gaps:
            gaps[article.page_id] = GapCandidate(
                article.page_id, article.title, rating.importance, rating.quality
            )
    return list(gaps.values())
