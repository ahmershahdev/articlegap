from collections.abc import Mapping

import pytest
from django.test import Client
from django.urls import reverse

from gaps.models import GapItem, GapItemCategory, RunStatus
from gaps.ranking import DEFAULT_WEIGHTS
from gaps.runs import enqueue_run

pytestmark = pytest.mark.django_db


@pytest.fixture
def results_url() -> str:
    run = enqueue_run("Semantic Web", "ur", DEFAULT_WEIGHTS)
    run.status = RunStatus.COMPLETED
    run.candidate_count = 4
    run.save(update_fields=["status", "candidate_count"])

    for rank, importance, quality, views, length, categories in (
        (1, "High-Class", "FA-Class", 800, 5000, ("café physics", "mathematics")),
        (2, "Mid-Class", "B-Class", 10, 1000, ("café physics",)),
        (3, "High-Class", "B-Class", None, None, ()),
        (4, "Low-Class", "Stub-Class", 0, 0, ("cafe physics",)),
    ):
        item = GapItem.objects.create(
            run=run,
            page_id=rank,
            rank=rank,
            title=f"Example article {rank}",
            importance=importance,
            quality=quality,
            total_views=views,
            length_bytes=length,
            metadata_checked=length is not None,
        )
        for key in categories:
            GapItemCategory.objects.create(item=item, key=key)

    return reverse("gap-run", args=[run.pk])


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ({}, [1, 2, 3, 4]),
        ({"importance": "High-Class"}, [1, 3]),
        ({"quality": "B-Class"}, [2, 3]),
        ({"min_views": 0}, [1, 2, 4]),
        ({"min_views": 10}, [1, 2]),
        ({"min_length": 1000, "max_length": 5000}, [1, 2]),
        ({"max_length": 0}, [4]),
        ({"category": "  CATEGORY:CAFE\u0301_Physics  "}, [1, 2]),
        (
            {
                "importance": "Mid-Class",
                "quality": "B-Class",
                "category": "Café physics",
                "min_views": 10,
                "min_length": 1000,
                "max_length": 1000,
            },
            [2],
        ),
        ({"category": "Unmatched topic"}, []),
    ],
)
def test_filters_saved_results_without_changing_rank(
    results_url: str, query: Mapping[str, str | int], expected: list[int]
) -> None:
    response = Client().get(results_url, query)
    assert response.status_code == 200
    assert [row.rank for row in response.context["results"]] == expected
    if not expected:
        assert b"No gaps match these filters" in response.content


@pytest.mark.parametrize(
    "query",
    [
        {"importance": "Other"},
        {"min_views": -1},
        {"min_length": 101, "max_length": 100},
        {"category": "Category:"},
    ],
)
def test_invalid_filters_show_the_form_with_errors(
    results_url: str, query: dict[str, str | int]
) -> None:
    response = Client().get(results_url, query)
    assert response.status_code == 400
    assert response.context["filters"].errors
    assert b"Apply filters" in response.content
    assert response.context["results"] is None
