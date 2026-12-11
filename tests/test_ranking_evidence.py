from pathlib import Path

from gaps.evidence import evaluate


def test_recorded_pilot_matches_the_published_counts() -> None:
    evidence_dir = Path(__file__).resolve().parents[1] / "docs" / "evidence"
    report = evaluate(evidence_dir)

    assert {
        project: {method: result[0] for method, result in methods.items()}
        for project, methods in report.items()
    } == {
        "Semantic Web": {"default": 1, "assessments": 1, "alphabetical": 2},
        "Pakistan": {"default": 2, "assessments": 1, "alphabetical": 0},
    }
