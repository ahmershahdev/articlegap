import json
import os
import sys
from datetime import date
from functools import partial
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode
from urllib.request import Request
from uuid import UUID

import django
from django.conf import settings
from django.core.management import call_command
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect
from django.urls import URLPattern, URLResolver, path

if TYPE_CHECKING:
    from gaps.sources.http import HTTPResponse

ORIGIN = os.environ.get("ARTICLEGAP_BROWSER_ORIGIN", "http://127.0.0.1:8768")
BIND = os.environ.get("ARTICLEGAP_BROWSER_BIND", "127.0.0.1:8768")
OAUTH_FIXTURE_PATH = "__fixture/oauth"
PROFILES = {
    "organiser": {"sub": 101, "username": "Fixture organiser"},
    "editor": {"sub": 102, "username": "Fixture editor"},
}
urlpatterns: list[URLPattern | URLResolver] = []


def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    mariadb = os.environ.get("ARTICLEGAP_BROWSER_DATABASE") == "mariadb"
    os.environ["DJANGO_SETTINGS_MODULE"] = (
        "config.settings.local_docker" if mariadb else "config.settings.development"
    )
    with TemporaryDirectory(prefix="articlegap-browser-") as directory:
        if not mariadb:
            settings.DATABASES["default"]["NAME"] = str(
                Path(directory) / "test.sqlite3"
            )
        settings.ROOT_URLCONF = __name__
        settings.WIKIMEDIA_OAUTH_CLIENT_ID = "playwright-fixture"
        settings.WIKIMEDIA_OAUTH_CLIENT_SECRET = token_urlsafe(18)
        settings.WIKIMEDIA_OAUTH_REDIRECT_URI = f"{ORIGIN}/auth/wikimedia/callback/"
        django.setup()
        from config.urls import urlpatterns as app_urls
        from gaps.sources.wikimedia_oauth import WikimediaOAuth

        urlpatterns.extend(
            [*app_urls, path(f"{OAUTH_FIXTURE_PATH}/authorize", authorize)]
        )
        seed()
        if mariadb:
            call_command("collectstatic", verbosity=0, interactive=False)
        with (
            patch(
                "gaps.sources.wikimedia_oauth.OAUTH_ROOT",
                f"{ORIGIN}/{OAUTH_FIXTURE_PATH}",
            ),
            patch(
                "accounts.views.WikimediaOAuth",
                partial(WikimediaOAuth, transport=fixture_oauth),
            ),
        ):
            call_command("runserver", BIND, use_reloader=False, verbosity=0)


def authorize(request: HttpRequest) -> HttpResponse:
    callback = settings.WIKIMEDIA_OAUTH_REDIRECT_URI
    code = request.COOKIES.get("fixture_oauth_role", "")
    state = request.GET.get("state", "")
    if request.GET.get("redirect_uri") != callback or code not in PROFILES or not state:
        return HttpResponseBadRequest("Unexpected fixture sign-in request.")
    return redirect(f"{callback}?{urlencode({'state': state, 'code': code})}")


def fixture_oauth(request: Request, _timeout: float) -> HTTPResponse:
    from gaps.sources.http import HTTPResponse
    from gaps.sources.wikimedia_oauth import OAUTH_ROOT

    if request.full_url == f"{OAUTH_ROOT}/access_token":
        assert request.data is not None
        params = parse_qs(request.data.decode("ascii"))
        assert params["grant_type"] == ["authorization_code"]
        assert params["code_verifier"]
        code = params["code"][0]
        assert code in PROFILES
        payload = {"access_token": code, "token_type": "Bearer"}
    elif request.full_url == f"{OAUTH_ROOT}/resource/profile":
        authorization = request.get_header("Authorization", "")
        payload = PROFILES[authorization.removeprefix("Bearer ")]
    else:
        raise AssertionError(f"Unexpected OAuth fixture request: {request.full_url}")
    return HTTPResponse(200, json.dumps(payload).encode())


def seed() -> None:
    from accounts.models import User
    from gaps.models import GapItem, GapRun, RunStatus, WorkItem, WorkList

    call_command("migrate", verbosity=0, interactive=False)
    run_id = UUID("42000000-0000-4000-8000-000000000001")
    if GapRun.objects.filter(pk=run_id).exists():
        return
    run = GapRun.objects.create(
        id=run_id,
        project="Semantic Web",
        language="ur",
        status=RunStatus.COMPLETED,
        importance_weight=50,
        quality_weight=30,
        pageviews_weight=20,
        window_start=date(2026, 11, 1),
        window_end=date(2026, 11, 30),
        candidate_count=51,
    )
    GapItem.objects.bulk_create(
        [
            GapItem(
                run=run,
                page_id=rank,
                rank=rank,
                title=f"Example article {rank}",
                importance="Low" if rank == 51 else "High",
                quality="Stub",
                total_views=0,
                importance_score=(52 - rank) / 2,
            )
            for rank in range(1, 52)
        ]
    )
    organiser = User.objects.create(
        username="example", wikimedia_username="Example editor"
    )
    work_list = WorkList.objects.create(
        pk=UUID("42000000-0000-4000-8000-000000000002"),
        run=run,
        name="Example work list",
        organiser=organiser,
    )
    WorkItem.objects.create(
        pk=1, work_list=work_list, gap=GapItem.objects.get(run=run, rank=1)
    )


if __name__ == "__main__":
    main()
