from decimal import Decimal

import pytest

from gaps.discovery import GapCandidate
from gaps.ranking import ScoreParts, ScoreWeights, rank_gaps
from gaps.sources.pageviews import PageviewStats


def test_ranks_by_importance_with_other_components_disabled() -> None:
    candidates = [
        GapCandidate(4, "Unknown importance", "Unknown-Class", "FA-Class"),
        GapCandidate(3, "Low importance", " Low-Class  ", "GA-Class"),
        GapCandidate(2, "High importance", "high", "Start-Class"),
        GapCandidate(1, "Top importance", "Top-Class", "Unassessed-Class"),
    ]
    results = rank_gaps(iter(candidates), {}, ScoreWeights(100, 0, 0))

    assert [row.candidate for row in results] == list(reversed(candidates))
    assert [row.rank for row in results] == [1, 2, 3, 4]
    assert [row.score_parts.importance for row in results] == [100, 75, 25, 0]
    assert candidates[0].page_id == 4


def test_ranks_quality_within_an_importance_tier() -> None:
    grades = [
        "FA",
        "FL",
        "A",
        "GA",
        "B",
        "C",
        "Start",
        "Stub",
        "List",
        "Unassessed",
        "Bespoke",
    ]
    candidates = [
        GapCandidate(index, f"Article {index:02}", "Mid-Class", f"{grade}-Class")
        for index, grade in enumerate(grades, start=1)
    ]

    ranked = rank_gaps(reversed(candidates), {}, ScoreWeights(50, 80, 0))
    assert [row.candidate for row in ranked] == candidates
    assert [row.score_parts.quality for row in ranked] == [
        80,
        80,
        70,
        60,
        50,
        40,
        30,
        20,
        10,
        0,
        0,
    ]


def test_ties_are_stable_across_input_order() -> None:
    candidates = [
        GapCandidate(4, "zeta", "Unknown-Class", "Custom-Class"),
        GapCandidate(1, "Beta", "NA-Class", "Unassessed-Class"),
        GapCandidate(3, "Alfa", "???-Class", "NA-Class"),
        GapCandidate(2, "ALFA", "", ""),
    ]
    ranked = rank_gaps(candidates, {})

    assert [row.candidate.page_id for row in ranked] == [2, 3, 1, 4]
    assert ranked == rank_gaps(reversed(candidates), {})
    assert rank_gaps([], {}) == []


def test_adds_pageview_points_and_can_change_the_order() -> None:
    candidates = [
        GapCandidate(1, "Stronger assessments", "High-Class", "B-Class"),
        GapCandidate(2, "More readers", "Mid-Class", "GA-Class"),
    ]
    stats = {1: PageviewStats(None, 0, 30), 2: PageviewStats(9_999, 22, 30)}
    ranked = rank_gaps(candidates, stats)

    assert [row.candidate.page_id for row in ranked] == [2, 1]
    assert ranked[0].pageviews == stats[2]
    assert ranked[0].score_parts == ScoreParts(
        Decimal("25.00"), Decimal("22.50"), Decimal("16.00")
    )
    assert ranked[0].score_parts.total == Decimal("63.50")
    assert ranked[1].score_parts.total == Decimal("56.25")
    assert [
        row.candidate.page_id
        for row in rank_gaps(candidates, stats, ScoreWeights(pageviews=0))
    ] == [1, 2]


def test_pageview_points_are_capped_and_preserve_zero_observations() -> None:
    candidates = [
        GapCandidate(index, str(index), "Top-Class", "FL-Class")
        for index in range(1, 4)
    ]
    stats = {
        1: PageviewStats(99_999, 30, 30),
        2: PageviewStats(1_000_000, 30, 30),
        3: PageviewStats(0, 30, 30),
    }
    ranked = rank_gaps(candidates, stats)

    assert [row.score_parts.total for row in ranked] == [100, 100, 80]
    assert ranked[2].pageviews == stats[3]


@pytest.mark.parametrize("values", [(0, 0, 0), (-1, 10, 20), (50, 101, 20)])
def test_rejects_invalid_weights(values: tuple[int, int, int]) -> None:
    with pytest.raises(ValueError, match="weight|Weight"):
        ScoreWeights(*values)
