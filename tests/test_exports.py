import csv
import json
from decimal import Decimal
from html import unescape
from io import StringIO

import pytest
from django.http import StreamingHttpResponse
from django.test import Client
from django.urls import reverse

from gaps.discovery import GapCandidate
from gaps.exports import wikitext_rows
from gaps.models import GapItem, GapItemCategory, GapRun, RunStatus
from gaps.ranking import DEFAULT_WEIGHTS, RankedGap, ScoreParts
from gaps.runs import enqueue_run

pytestmark = pytest.mark.django_db

FILTERS: dict[str, str | int] = {"category": "Category:Café science", "min_views": 0}


@pytest.fixture
def run() -> GapRun:
    run = enqueue_run("Semantic Web", "ur", DEFAULT_WEIGHTS)
    run.status = RunStatus.COMPLETED
    run.candidate_count = 4
    run.save(update_fields=["status", "candidate_count"])
    for rank, title, category, views, observed in (
        (1, "Unrelated article", "other", 80, 30),
        (2, 'Café, "quoted" [edition]', "café science", 0, 30),
        (3, "＝1+1", "café science", 250, 20),
        (4, "Missing Pageviews", "café science", None, 0),
    ):
        item = GapItem.objects.create(
            run=run,
            page_id=100 + rank,
            rank=rank,
            title=title,
            importance="High-Class",
            quality="B-Class",
            length_bytes=2000,
            total_views=views,
            observed_days=observed,
            importance_score=Decimal("37.50"),
            quality_score=Decimal("18.75"),
            pageviews_score=Decimal("0.00"),
        )
        GapItemCategory.objects.create(item=item, key=category)
    return run


def test_exports_use_the_same_filters_and_original_ranks(run: GapRun) -> None:
    client = Client()
    page = client.get(reverse("gap-run", args=[run.pk]), FILTERS)
    assert [row.rank for row in page.context["results"]] == [2, 3]
    html = unescape(page.content.decode())
    assert "data-codex-table data-paginate" in html
    assert 'data-value="56.25"' in html
    assert ">Café, " in html
    for kind in ("csv", "json", "wikitext"):
        url = reverse("gap-run-export", args=[run.url_key, kind], query=FILTERS)
        assert f'href="{url}"' in html

    csv_response = client.get(reverse("gap-run-export", args=[run.pk, "csv"]), FILTERS)
    assert isinstance(csv_response, StreamingHttpResponse)
    assert csv_response["Content-Type"] == "text/csv; charset=utf-8"
    assert (
        csv_response["Content-Disposition"]
        == f'attachment; filename="articlegap-{run.pk}.csv"'
    )
    csv_data = b"".join(csv_response.streaming_content).decode("utf-8-sig")
    rows = list(csv.DictReader(StringIO(csv_data)))
    assert [row["rank"] for row in rows] == ["2", "3"]
    assert rows[0]["title"] == 'Café, "quoted" [edition]'
    assert rows[0]["pageviews"] == "0"
    assert rows[0]["score"] == "56.25"
    assert rows[1]["title"] == "'＝1+1"

    json_response = client.get(
        reverse("gap-run-export", args=[run.pk, "json"]), FILTERS
    )
    assert isinstance(json_response, StreamingHttpResponse)
    assert json_response["Content-Type"] == "application/json; charset=utf-8"
    data = json.loads(b"".join(json_response.streaming_content))
    assert data["run"]["project"] == "Semantic Web"
    assert data["run"]["pageview_window"]["start"] == run.window_start.isoformat()
    assert [row["rank"] for row in data["results"]] == [2, 3]
    assert data["results"][0]["length_bytes"] == 2000
    assert data["results"][0]["score"] == 56.25
    assert data["results"][1]["title"] == "＝1+1"
    assert data["results"][1]["observed_days"] == 20

    wiki_response = client.get(
        reverse("gap-run-export", args=[run.pk, "wikitext"]), FILTERS
    )
    assert isinstance(wiki_response, StreamingHttpResponse)
    assert wiki_response["Content-Type"] == "text/plain; charset=utf-8"
    assert wiki_response["Content-Disposition"].startswith("inline;")
    table = b"".join(wiki_response.streaming_content).decode()
    assert table.startswith('{| class="wikitable sortable"\n')
    assert table.endswith("|}\n")
    assert table.count("\n|-\n") == 2
    assert (
        '[https://en.wikipedia.org/?curid=102 Café, "quoted" &#91;edition&#93;]'
        in table
    )
    assert "| 0\n| 30/30\n" in table


@pytest.mark.parametrize("kind", ["csv", "json", "wikitext"])
def test_empty_and_invalid_export_filters(run: GapRun, kind: str) -> None:
    url = reverse("gap-run-export", args=[run.pk, kind])
    response = Client().get(url, {"min_views": -1})
    assert response.status_code == 400

    empty = Client().get(url, {"category": "Unmatched"})
    assert isinstance(empty, StreamingHttpResponse)
    data = b"".join(empty.streaming_content).decode("utf-8-sig")
    if kind == "csv":
        assert list(csv.DictReader(StringIO(data))) == []
    elif kind == "json":
        assert json.loads(data)["results"] == []
    else:
        assert "\n|-\n" not in data


def test_unavailable_exports_and_unsupported_methods(run: GapRun) -> None:
    client = Client()
    url = reverse("gap-run-export", args=[run.pk, "csv"])
    assert client.post(url).status_code == 405
    assert (
        client.get(reverse("gap-run-export", args=[run.pk, "xml"])).status_code == 404
    )
    run.status = RunStatus.RUNNING
    run.save(update_fields=["status"])
    assert client.get(url).status_code == 409


def test_wikitext_treats_saved_markup_as_literal_text() -> None:
    article = GapCandidate(7, "A title\n| {{example}}", "'''Top'''", "B-Class")
    row = RankedGap(1, article, ScoreParts(Decimal(50), Decimal(10), Decimal(0)), None)
    content = "".join(wikitext_rows([row]))
    assert "A title &#124; &#123;&#123;example&#125;&#125;" in content
    assert "&#39;&#39;&#39;Top&#39;&#39;&#39;" in content
    assert "\n| {{example}}" not in content
