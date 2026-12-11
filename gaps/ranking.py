from collections.abc import Iterable
from dataclasses import dataclass

from .discovery import GapCandidate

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
class ScoreParts:
    importance: int
    quality: int


@dataclass(frozen=True)
class RankedGap:
    rank: int
    candidate: GapCandidate
    score_parts: ScoreParts


def rank_gaps(candidates: Iterable[GapCandidate]) -> list[RankedGap]:
    scored = [(candidate, _score(candidate)) for candidate in candidates]
    scored.sort(key=_order)
    return [
        RankedGap(rank, candidate, parts)
        for rank, (candidate, parts) in enumerate(scored, start=1)
    ]


def _score(candidate: GapCandidate) -> ScoreParts:
    importance = candidate.importance.strip().lower().removesuffix("-class")
    quality = candidate.quality.strip().lower().removesuffix("-class")
    return ScoreParts(IMPORTANCE.get(importance, 0), QUALITY.get(quality, 0))


def _order(scored: tuple[GapCandidate, ScoreParts]) -> tuple[int, int, str, int]:
    candidate, parts = scored
    return (
        -parts.importance,
        -parts.quality,
        candidate.title.casefold(),
        candidate.page_id,
    )
