import json
from uuid import uuid4

import pytest
from django.http import StreamingHttpResponse
from django.test import Client
from django.urls import reverse

from gaps.models import GapItem, GapRun, RunStatus
from gaps.ranking import DEFAULT_WEIGHTS
from gaps.runs import enqueue_run

pytestmark = pytest.mark.django_db


@pytest.fixture
def completed() -> GapRun:
    run = enqueue_run("Semantic Web", "ur", DEFAULT_WEIGHTS)
    run.status = RunStatus.COMPLETED
    run.save(update_fields=["status"])
    GapItem.objects.bulk_create(
        [
            GapItem(run=run, rank=2, page_id=70, title="SPARQL", importance="High"),
            GapItem(run=run, rank=1, page_id=71, title="JSON-LD", importance="Top"),
        ]
    )
    return run


def test_api_uses_export_records_and_paginates_in_rank_order(
    client: Client, completed: GapRun
) -> None:
    url = reverse("api-v1-run", args=[completed.pk])
    export_url = reverse("gap-run-export", args=[completed.url_key, "json"])
    export = client.get(export_url)
    assert isinstance(export, StreamingHttpResponse)
    exported = json.loads(b"".join(export.streaming_content))
    results = []
    for page in [1, 2]:
        response = client.get(url, {"page": page, "page_size": 1})
        assert response.status_code == 200
        assert response.headers["X-Robots-Tag"] == "noindex"
        assert response.json()["pagination"] == {
            "page": page,
            "page_size": 1,
            "total_results": 2,
            "total_pages": 2,
        }
        assert response.json()["run"] == exported["run"]
        results.extend(response.json()["results"])
    assert results == exported["results"]
    assert [item["title"] for item in results] == ["JSON-LD", "SPARQL"]


def test_api_filters_and_validates_the_query(client: Client, completed: GapRun) -> None:
    url = reverse("api-v1-run", args=[completed.url_key])
    response = client.get(url, {"importance": "High"})
    assert [row["rank"] for row in response.json()["results"]] == [2]
    empty = client.get(url, {"category": "Category:Missing"})
    assert empty.status_code == 200
    assert empty.json()["results"] == []
    assert empty.json()["pagination"]["total_pages"] == 1
    invalid = client.get(url, {"page_size": 101, "page": 0, "min_views": -1})
    assert invalid.status_code == 400
    assert set(invalid.json()["fields"]) == {"page", "page_size", "min_views"}
    missing_page = client.get(url, {"page": 3})
    assert missing_page.status_code == 404
    assert missing_page.json() == {"error": "page_not_found"}


def test_api_only_exposes_completed_runs_to_read_methods(
    client: Client, completed: GapRun
) -> None:
    queued = enqueue_run("Pakistan", "ur", DEFAULT_WEIGHTS)
    for identifier in (queued.pk, uuid4()):
        response = client.get(reverse("api-v1-run", args=[identifier]))
        assert response.status_code == 404
        assert response.json() == {"error": "run_not_found"}
    url = reverse("api-v1-run", args=[completed.pk])
    assert client.head(url).status_code == 200
    assert client.post(url).status_code == 405
    assert client.delete(url).status_code == 405
