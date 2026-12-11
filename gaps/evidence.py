import json
from pathlib import Path
from typing import TypedDict, cast

from .discovery import GapCandidate
from .ranking import ScoreWeights, rank_gaps
from .sources.pageviews import PageviewStats


class CapturedViews(TypedDict):
    total_views: int | None
    observed_days: int
    requested_days: int


class PilotEntry(TypedDict):
    page_id: int
    title: str
    importance: str
    quality: str
    pageviews: CapturedViews


class Pilot(TypedDict):
    projects: dict[str, list[PilotEntry]]


def evaluate(directory: Path) -> dict[str, dict[str, tuple[int, list[str]]]]:
    pilot = cast(
        Pilot, json.loads((directory / "pilot.json").read_text(encoding="utf-8"))
    )
    shortlists = cast(
        dict[str, dict[str, str]],
        json.loads((directory / "shortlists.json").read_text(encoding="utf-8")),
    )
    report = {}
    for project, entries in pilot["projects"].items():
        shortlisted = set(shortlists[project])
        candidates = [
            GapCandidate(
                row["page_id"], row["title"], row["importance"], row["quality"]
            )
            for row in entries
        ]
        if len(shortlisted) != 3 or not shortlisted <= {
            row.title for row in candidates
        }:
            raise ValueError(f"Expected three verified shortlist titles for {project}.")
        views = {row["page_id"]: PageviewStats(**row["pageviews"]) for row in entries}
        methods = {
            "default": [row.candidate.title for row in rank_gaps(candidates, views)],
            "assessments": [
                row.candidate.title
                for row in rank_gaps(candidates, {}, ScoreWeights(pageviews=0))
            ],
            "alphabetical": sorted((row.title for row in candidates), key=str.casefold),
        }
        report[project] = {
            method: (len(shortlisted.intersection(order[:3])), order[:3])
            for method, order in methods.items()
        }
    return report


if __name__ == "__main__":
    for name, methods in evaluate(Path("docs/evidence")).items():
        print(name)
        for method, (hits, titles) in methods.items():
            print(f"  {method}: {hits}/3 - {', '.join(titles)}")
