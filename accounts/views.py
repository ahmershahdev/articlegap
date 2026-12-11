from secrets import compare_digest, token_urlsafe
from time import time
from urllib.parse import urlsplit
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.hashers import make_password
from django.contrib.sessions.backends.base import UpdateError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from gaps.sources.wikimedia_oauth import (
    WikimediaIdentity,
    WikimediaOAuth,
    WikimediaOAuthError,
)

from .models import User

SESSION_KEY = "wikimedia_sign_in"
SIGN_IN_TTL = 10 * 60


def _client() -> WikimediaOAuth | None:
    client_id = settings.WIKIMEDIA_OAUTH_CLIENT_ID
    client_secret = settings.WIKIMEDIA_OAUTH_CLIENT_SECRET
    redirect_uri = settings.WIKIMEDIA_OAUTH_REDIRECT_URI
    if not all((client_id, client_secret, redirect_uri)):
        return None
    try:
        url = urlsplit(redirect_uri)
        hostname = url.hostname
    except ValueError:
        return None
    if not hostname or url.username is not None or url.query or url.fragment:
        return None
    local = (
        (settings.DEBUG or settings.WIKIMEDIA_OAUTH_ALLOW_LOOPBACK_HTTP)
        and url.scheme == "http"
        and hostname in {"localhost", "127.0.0.1", "::1"}
    )
    if url.scheme != "https" and not local:
        return None
    return WikimediaOAuth(client_id, client_secret, redirect_uri)


def sign_in_context(request: HttpRequest) -> dict[str, bool]:
    return {"wikimedia_sign_in_enabled": _client() is not None}


@never_cache
@require_POST
def start_sign_in(request: HttpRequest) -> HttpResponse:
    destination = request.POST.get("next", "")
    if not destination.startswith("/") or not url_has_allowed_host_and_scheme(
        destination, allowed_hosts=set()
    ):
        destination = reverse("gap-search")
    if request.user.is_authenticated:
        return redirect(destination)
    client = _client()
    if client is None:
        return _sign_in_error(request, _("Wikimedia sign-in is unavailable."), 503)

    state = token_urlsafe(32)
    verifier = token_urlsafe(48)
    request.session[SESSION_KEY] = {
        "state": state,
        "verifier": verifier,
        "issued": int(time()),
        "destination": destination,
    }
    return redirect(client.authorization_url(state, verifier))


@never_cache
@require_GET
def callback(request: HttpRequest) -> HttpResponse:
    response = _finish_sign_in(request)
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def _finish_sign_in(request: HttpRequest) -> HttpResponse:
    pending = _take_sign_in(request)
    if pending is None:
        return _sign_in_error(
            request, _("This sign-in request is invalid or expired. Start again."), 400
        )
    verifier, destination = pending
    if request.GET.get("error") == "access_denied":
        return _sign_in_error(request, _("Wikimedia sign-in was canceled."), 400)
    codes = request.GET.getlist("code")
    if "error" in request.GET or len(codes) != 1 or not codes[0]:
        return _sign_in_error(
            request, _("Wikimedia did not complete sign-in. Start again."), 400
        )
    client = _client()
    if client is None:
        return _sign_in_error(request, _("Wikimedia sign-in is unavailable."), 503)

    try:
        identity = client.identity(codes[0], verifier)
    except WikimediaOAuthError:
        return _sign_in_error(
            request, _("Could not verify your Wikimedia account. Try again."), 502
        )
    user = _user_for(identity)
    if not user.is_active:
        return _sign_in_error(request, _("This ArticleGap account is inactive."), 403)
    login(request, user)
    return redirect(destination)


@never_cache
@require_POST
def sign_out(request: HttpRequest) -> HttpResponse:
    logout(request)
    return redirect("gap-search")


def _take_sign_in(request: HttpRequest) -> tuple[str, str] | None:
    pending = request.session.get(SESSION_KEY)
    states = request.GET.getlist("state")
    if not isinstance(pending, dict) or len(states) != 1 or not states[0].isascii():
        return None
    expected = pending.get("state")
    if not isinstance(expected, str) or not compare_digest(states[0], expected):
        return None
    request.session.pop(SESSION_KEY)
    try:
        # Save consumption before the exchange so it persists even if the provider fails.
        request.session.save()
    except UpdateError:
        return None
    verifier = pending.get("verifier")
    issued = pending.get("issued")
    if (
        not isinstance(verifier, str)
        or type(issued) is not int
        or not 0 <= time() - issued <= SIGN_IN_TTL
    ):
        return None
    destination = pending.get("destination")
    return verifier, destination if isinstance(destination, str) else reverse(
        "gap-search"
    )


def _user_for(identity: WikimediaIdentity) -> User:
    user, _ = User.objects.get_or_create(
        wikimedia_id=identity.user_id,
        defaults={
            "username": f"wm-{uuid4().hex}",
            "wikimedia_username": identity.username,
            "password": make_password(None),
        },
    )
    if user.wikimedia_username != identity.username:
        user.wikimedia_username = identity.username
        user.save(update_fields=["wikimedia_username"])
    return user


def _sign_in_error(request: HttpRequest, message: str, status: int) -> HttpResponse:
    return render(
        request, "accounts/sign_in_error.html", {"message": message}, status=status
    )
