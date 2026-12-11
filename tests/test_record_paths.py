from urllib.parse import unquote
from uuid import UUID

import pytest
from django.test import Client
from django.urls import resolve, reverse

from gaps.paths import record_key
from gaps.ranking import DEFAULT_WEIGHTS
from gaps.runs import enqueue_run

RECORD_ID = UUID("42000000-0000-4000-8000-000000000001")


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("Semantic_Web", "semantic-web"),
        ("ادارتی مہم", "ادارتی-مہم"),
        ("…", "article-gap"),
        ("a" * 100, "a" * 64),
    ],
)
def test_readable_paths_resolve_to_the_original_id(title: str, slug: str) -> None:
    key = record_key(title, RECORD_ID)
    assert key == f"{slug}-{RECORD_ID}"
    path = reverse("work-list-detail", args=[key])
    assert resolve(unquote(path)).kwargs["list_id"] == RECORD_ID


@pytest.mark.django_db
def test_preexisting_run_link_still_opens_the_same_run(client: Client) -> None:
    run = enqueue_run("Semantic Web", "ur", DEFAULT_WEIGHTS)
    legacy_url = reverse("gap-run", args=[run.pk])
    readable_url = reverse("gap-run", args=[run.url_key])
    assert legacy_url != readable_url
    for url in (legacy_url, readable_url):
        response = client.get(url)
        assert response.status_code == 200
        assert response.context["run"].pk == run.pk
        assert response.headers["X-Robots-Tag"] == "noindex"


def test_language_switch_preserves_readable_paths_and_query_strings(
    client: Client,
) -> None:
    path = reverse(
        "gap-run",
        args=[record_key("Semantic Web", RECORD_ID)],
        query={"importance": "Top"},
    )
    response = client.post(reverse("set_language"), {"language": "ur", "next": path})
    assert response.headers["Location"] == path
    assert response.cookies["django_language"].value == "ur"

    rejected = client.post(
        reverse("set_language"), {"language": "en", "next": "//example.org/path"}
    )
    assert rejected.headers["Location"] == "/"
    assert client.put(reverse("set_language")).status_code == 405
