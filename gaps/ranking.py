from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from math import log10

from .discovery import GapCandidate
from .sources.pageviews import PageviewStats

IMPORTANCE = {"top": 4, "high": 3, "mid": 2, "low": 1}
QUALITY = {
    "fa": 8,
    "fl": 8,
    "a": 7,
    "ga": 6,
    "b": 5,
    "c": 4,
    "start": 3,
    "stub": 2,
    "list": 1,
}


@dataclass(frozen=True)
class ScoreWeights:
    importance: int = 50
    quality: int = 30
    pageviews: int = 20

    def __post_init__(self) -> None:
        weights = (self.importance, self.quality, self.pageviews)
        if any(type(weight) is not int or not 0 <= weight <= 100 for weight in weights):
            raise ValueError("Weights must be whole numbers from 0 to 100.")
        if not any(weights):
            raise ValueError("Set at least one weight above zero.")


DEFAULT_WEIGHTS = ScoreWeights()


@dataclass(frozen=True)
class ScoreParts:
    importance: Decimal
    quality: Decimal
    pageviews: Decimal

    @property
    def total(self) -> Decimal:
        return self.importance + self.quality + self.pageviews


@dataclass(frozen=True)
class RankedGap:
    rank: int
    candidate: GapCandidate
    score_parts: ScoreParts
    pageviews: PageviewStats | None


def rank_gaps(
    candidates: Iterable[GapCandidate],
    pageviews: Mapping[int, PageviewStats],
    weights: ScoreWeights = DEFAULT_WEIGHTS,
) -> list[RankedGap]:
    scored = []
    for candidate in candidates:
        views = pageviews.get(candidate.page_id)
        parts = _score(
            candidate, weights, views.total_views if views is not None else None
        )
        scored.append((candidate, parts, views))
    scored.sort(
        key=lambda row: (-row[1].total, row[0].title.casefold(), row[0].page_id)
    )
    return [
        RankedGap(rank, candidate, parts, views)
        for rank, (candidate, parts, views) in enumerate(scored, start=1)
    ]


def _score(
    candidate: GapCandidate, weights: ScoreWeights, views: int | None
) -> ScoreParts:
    importance = candidate.importance.strip().lower().removesuffix("-class")
    quality = candidate.quality.strip().lower().removesuffix("-class")
    view_fraction = log10(1 + min(views or 0, 99_999)) / 5
    return ScoreParts(
        round(Decimal(IMPORTANCE.get(importance, 0) * weights.importance) / 4, 2),
        round(Decimal(QUALITY.get(quality, 0) * weights.quality) / 8, 2),
        round(Decimal(str(view_fraction)) * weights.pageviews, 2),
    )
