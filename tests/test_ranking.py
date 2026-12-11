from gaps.discovery import GapCandidate
from gaps.ranking import ScoreParts, rank_gaps


def test_ranks_by_importance_before_quality() -> None:
    candidates = [
        GapCandidate(4, "Unknown importance", "Unknown-Class", "FA-Class"),
        GapCandidate(3, "Low importance", " Low-Class  ", "GA-Class"),
        GapCandidate(2, "High importance", "high", "Start-Class"),
        GapCandidate(1, "Top importance", "Top-Class", "Unassessed-Class"),
    ]
    results = rank_gaps(iter(candidates))

    assert [row.candidate for row in results] == list(reversed(candidates))
    assert [row.rank for row in results] == [1, 2, 3, 4]
    assert [row.score_parts for row in results] == [
        ScoreParts(4, 0),
        ScoreParts(3, 3),
        ScoreParts(1, 6),
        ScoreParts(0, 8),
    ]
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

    ranked = rank_gaps(reversed(candidates))
    assert [row.candidate for row in ranked] == candidates
    assert [row.score_parts.quality for row in ranked] == [
        8,
        8,
        7,
        6,
        5,
        4,
        3,
        2,
        1,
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
    ranked = rank_gaps(candidates)

    assert [row.candidate.page_id for row in ranked] == [2, 3, 1, 4]
    assert ranked == rank_gaps(reversed(candidates))
    assert rank_gaps([]) == []
