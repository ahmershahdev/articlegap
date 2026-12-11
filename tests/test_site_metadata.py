import json
import re
from xml.etree import ElementTree

import pytest
from django.test import Client
from django.urls import reverse

from accounts.models import User
from config.metadata import SITE_ORIGIN
from gaps.models import RunStatus, WorkList
from gaps.ranking import DEFAULT_WEIGHTS
from gaps.runs import enqueue_run


def test_public_home_declares_the_maintainer_and_sharing_url(client: Client) -> None:
    response = client.get("/?utm_source=example")
    html = response.content.decode()
    assert response.status_code == 200
    assert "X-Robots-Tag" not in response.headers
    assert f'<link rel="canonical" href="{SITE_ORIGIN}/">' in html
    assert f'property="og:url" content="{SITE_ORIGIN}/"' in html
    assert (
        f'property="og:image" content="{SITE_ORIGIN}/static/site/social-card.png"'
        in html
    )
    assert 'name="twitter:card" content="summary_large_image"' in html
    assert 'href="https://ahmershah.dev"' in html
    assert 'href="mailto:support@ahmershah.dev"' in html

    data = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    assert data is not None
    graph = json.loads(data.group(1))["@graph"]
    assert {entry["@type"] for entry in graph} == {
        "Person",
        "WebSite",
        "WebApplication",
    }
    maintainer = next(entry for entry in graph if entry["@type"] == "Person")
    assert maintainer["email"] == "support@ahmershah.dev"


def test_crawler_endpoints_only_advertise_the_public_home(client: Client) -> None:
    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert f"Sitemap: {SITE_ORIGIN}/sitemap.xml" in robots.content.decode()

    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert sitemap.headers["Content-Type"] == "application/xml; charset=utf-8"
    assert "X-Robots-Tag" not in sitemap.headers
    nodes = ElementTree.fromstring(sitemap.content).findall(".//{*}loc")
    assert [node.text for node in nodes] == [f"{SITE_ORIGIN}/"]
    assert client.get("/favicon.ico")["Location"] == "/static/site/favicon.ico"


@pytest.mark.django_db
def test_saved_pages_show_breadcrumbs_without_becoming_indexable(
    client: Client,
) -> None:
    run = enqueue_run("Semantic Web", "ur", DEFAULT_WEIGHTS)
    run.status = RunStatus.COMPLETED
    run.save(update_fields=["status"])
    organiser = User.objects.create(username="fixture")
    work_list = WorkList.objects.create(
        run=run, organiser=organiser, name="Workshop plan"
    )
    run_path = reverse("gap-run", args=[run.pk])
    list_path = reverse("work-list-detail", args=[work_list.pk])

    for url in (run_path, list_path):
        response = client.get(url)
        assert response.status_code == 200
        assert response.headers["X-Robots-Tag"] == "noindex"
        assert b'aria-label="Breadcrumbs"' in response.content
        assert b'aria-current="page"' in response.content
        assert b'rel="canonical"' not in response.content
        assert b"application/ld+json" not in response.content

    exported = client.get(reverse("gap-run-export", args=[run.pk, "json"]))
    assert exported.status_code == 200
    assert exported.headers["X-Robots-Tag"] == "noindex"
