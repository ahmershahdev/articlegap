import json
from base64 import urlsafe_b64encode
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest
from django.conf import LazySettings
from django.test import Client
from django.urls import reverse

from accounts.models import User
from accounts.views import SESSION_KEY, SIGN_IN_TTL
from gaps.sources.http import HTTPResponse
from gaps.sources.wikimedia_oauth import OAUTH_ROOT, WikimediaOAuth, WikimediaOAuthError

CALLBACK = "https://articlegap.example/auth/wikimedia/callback/"


def reply(payload: object, status: int = 200) -> HTTPResponse:
    return HTTPResponse(status, json.dumps(payload).encode())


class Provider:
    def __init__(self) -> None:
        self.requests: list[Request] = []
        self.token = reply(
            {
                "token_type": "Bearer",
                "access_token": "example.access.token",
                "refresh_token": "example-refresh",
            }
        )
        self.profile = reply(
            {
                "sub": "12345",
                "username": "Example editor",
                "email": "ignore@example.org",
            }
        )

    def __call__(self, request: Request, timeout: float) -> HTTPResponse:
        assert timeout == 15
        self.requests.append(request)
        if request.full_url == f"{OAUTH_ROOT}/access_token":
            return self.token
        assert request.full_url == f"{OAUTH_ROOT}/resource/profile"
        return self.profile


@pytest.fixture
def provider(settings: LazySettings, monkeypatch: pytest.MonkeyPatch) -> Provider:
    settings.WIKIMEDIA_OAUTH_CLIENT_ID = "example-client"
    settings.WIKIMEDIA_OAUTH_CLIENT_SECRET = "example-secret"
    settings.WIKIMEDIA_OAUTH_REDIRECT_URI = CALLBACK
    provider = Provider()

    def make_client(
        client_id: str, client_secret: str, redirect_uri: str
    ) -> WikimediaOAuth:
        return WikimediaOAuth(
            client_id, client_secret, redirect_uri, transport=provider
        )

    monkeypatch.setattr("accounts.views.WikimediaOAuth", make_client)
    return provider


def start(client: Client) -> dict[str, list[str]]:
    response = client.post(reverse("wikimedia-sign-in"))
    assert response.status_code == 302
    return parse_qs(urlsplit(response.headers["Location"]).query)


def complete(client: Client, state: str) -> int:
    return client.get(
        reverse("wikimedia-callback"), {"code": "example-code", "state": state}
    ).status_code


@pytest.mark.django_db
def test_loopback_http_callback_requires_local_settings(
    client: Client, provider: Provider, settings: LazySettings
) -> None:
    settings.DEBUG = False
    callback = "http://127.0.0.1:8780/auth/wikimedia/callback/"
    settings.WIKIMEDIA_OAUTH_REDIRECT_URI = callback
    assert client.post(reverse("wikimedia-sign-in")).status_code == 503

    settings.WIKIMEDIA_OAUTH_ALLOW_LOOPBACK_HTTP = True
    assert start(client)["redirect_uri"] == [callback]
    assert provider.requests == []

    settings.WIKIMEDIA_OAUTH_REDIRECT_URI = "http://articlegap.example/callback/"
    assert client.post(reverse("wikimedia-sign-in")).status_code == 503


@pytest.mark.django_db
def test_identity_only_sign_in_and_csrf_protected_sign_out(provider: Provider) -> None:
    client = Client(enforce_csrf_checks=True)
    home = client.get(reverse("gap-search"))
    assert b"Sign in with Wikimedia" in home.content
    start_url = reverse("wikimedia-sign-in")
    assert client.get(start_url).status_code == 405
    assert client.post(start_url).status_code == 403
    start_response = client.post(
        start_url, headers={"X-CSRFToken": client.cookies["csrftoken"].value}
    )
    assert start_response.status_code == 302
    location = urlsplit(start_response.headers["Location"])
    assert (
        f"{location.scheme}://{location.netloc}{location.path}"
        == f"{OAUTH_ROOT}/authorize"
    )
    query = parse_qs(location.query)
    state = query["state"][0]
    pending = client.session
    pending_id = pending.session_key
    verifier = pending[SESSION_KEY]["verifier"]
    challenge = (
        urlsafe_b64encode(sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )
    assert query == {
        "response_type": ["code"],
        "client_id": ["example-client"],
        "redirect_uri": [CALLBACK],
        "scope": ["mwoauth-authonly"],
        "state": [state],
        "code_challenge_method": ["S256"],
        "code_challenge": [challenge],
    }

    response = client.get(
        reverse("wikimedia-callback"), {"code": "example-code", "state": state}
    )
    assert response.status_code == 302
    assert response.headers["Location"] == reverse("gap-search")
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "no-store" in response.headers["Cache-Control"]
    token_request, profile_request = provider.requests
    assert token_request.get_method() == "POST"
    assert isinstance(token_request.data, bytes)
    assert parse_qs(token_request.data.decode()) == {
        "grant_type": ["authorization_code"],
        "client_id": ["example-client"],
        "client_secret": ["example-secret"],
        "redirect_uri": [CALLBACK],
        "code": ["example-code"],
        "code_verifier": [verifier],
    }
    assert profile_request.get_header("Authorization") == "Bearer example.access.token"
    assert profile_request.get_header("User-agent", "").startswith("ArticleGap/")

    user = User.objects.get(wikimedia_id=12345)
    assert user.wikimedia_username == "Example editor"
    assert not user.has_usable_password()
    assert not user.email
    assert client.session.session_key != pending_id
    assert set(client.session.keys()) == {
        "_auth_user_id",
        "_auth_user_backend",
        "_auth_user_hash",
    }
    assert complete(client, state) == 400
    assert len(provider.requests) == 2

    home = client.get(reverse("gap-search"))
    assert b"Example editor" in home.content
    sign_out = reverse("sign-out")
    assert client.get(sign_out).status_code == 405
    assert client.post(sign_out).status_code == 403
    assert (
        client.post(
            sign_out, headers={"X-CSRFToken": client.cookies["csrftoken"].value}
        ).status_code
        == 302
    )
    assert "_auth_user_id" not in client.session


@pytest.mark.django_db
def test_central_id_survives_a_rename_and_distinguishes_same_names(
    provider: Provider,
) -> None:
    first = Client()
    assert complete(first, start(first)["state"][0]) == 302
    original = User.objects.get(wikimedia_id=12345)

    provider.profile = reply({"sub": 12345, "username": "Renamed editor"})
    second = Client()
    assert complete(second, start(second)["state"][0]) == 302
    original.refresh_from_db()
    assert original.wikimedia_username == "Renamed editor"
    assert second.session["_auth_user_id"] == str(original.pk)

    provider.profile = reply({"sub": 12346, "username": "Renamed editor"})
    third = Client()
    assert complete(third, start(third)["state"][0]) == 302
    assert third.session["_auth_user_id"] != str(original.pk)
    assert User.objects.count() == 2


@pytest.mark.django_db
def test_invalid_expired_and_denied_callbacks_do_not_reach_the_provider(
    provider: Provider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("accounts.views.time", lambda: 1_000.0)
    client = Client()
    state = start(client)["state"][0]
    assert complete(Client(), state) == 400
    assert complete(client, "foreign-state") == 400
    assert complete(client, "café") == 400
    assert (
        client.get(
            reverse("wikimedia-callback"),
            {"state": [state, state], "code": "example-code"},
        ).status_code
        == 400
    )
    monkeypatch.setattr("accounts.views.time", lambda: 1_001.0 + SIGN_IN_TTL)
    assert complete(client, state) == 400

    state = start(client)["state"][0]
    denied = client.get(
        reverse("wikimedia-callback"), {"state": state, "error": "access_denied"}
    )
    assert b"sign-in was canceled" in denied.content
    assert complete(client, state) == 400
    assert provider.requests == []


@pytest.mark.django_db
def test_failed_exchange_consumes_state_and_keeps_provider_details_private(
    provider: Provider,
) -> None:
    client = Client()
    state = start(client)["state"][0]
    provider.token = reply({"error_description": "private details"}, status=503)
    response = client.get(
        reverse("wikimedia-callback"), {"code": "example-code", "state": state}
    )
    assert response.status_code == 502
    assert b"private details" not in response.content
    assert complete(client, state) == 400
    assert len(provider.requests) == 1
    assert not User.objects.exists()


@pytest.mark.parametrize(
    "token",
    [
        {"token_type": "Bearer", "access_token": "example", "scope": "editpage"},
        {"token_type": "Bearer", "access_token": "invalid\r\n"},
        {"token_type": "Other", "access_token": "example"},
    ],
)
def test_unexpected_tokens_never_reach_the_profile_api(token: dict[str, str]) -> None:
    provider = Provider()
    provider.token = reply(token)
    with pytest.raises(WikimediaOAuthError, match="unexpected access token"):
        WikimediaOAuth(
            "example-client", "example-secret", CALLBACK, transport=provider
        ).identity("example-code", "verifier")
    assert len(provider.requests) == 1


@pytest.mark.parametrize("subject", [True, 0, "unknown", 2**63])
def test_invalid_central_accounts_are_rejected(subject: object) -> None:
    provider = Provider()
    provider.profile = reply({"sub": subject, "username": "Example editor"})
    with pytest.raises(WikimediaOAuthError, match="invalid account ID"):
        WikimediaOAuth(
            "example-client", "example-secret", CALLBACK, transport=provider
        ).identity("example-code", "verifier")


def test_sign_in_is_hidden_without_valid_configuration(settings: LazySettings) -> None:
    settings.WIKIMEDIA_OAUTH_CLIENT_ID = "example-client"
    settings.WIKIMEDIA_OAUTH_CLIENT_SECRET = "example-secret"
    settings.WIKIMEDIA_OAUTH_REDIRECT_URI = (
        "http://articlegap.example/auth/wikimedia/callback/"
    )
    settings.DEBUG = False
    client = Client()
    assert b"Sign in with Wikimedia" not in client.get(reverse("gap-search")).content
    assert client.post(reverse("wikimedia-sign-in")).status_code == 503


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("destination", "expected"),
    [
        ("/work-lists/abc/?page=2", "/work-lists/abc/?page=2"),
        (
            "/runs/abc/work-lists/new/?importance=High",
            "/runs/abc/work-lists/new/?importance=High",
        ),
        ("//example.org/work-lists/", "/"),
        ("https://example.org/work-lists/", "/"),
        ("/\\example.org/work-lists/", "/"),
    ],
)
def test_sign_in_redirects_only_to_local_paths(
    provider: Provider, destination: str, expected: str
) -> None:
    client = Client()
    response = client.post(reverse("wikimedia-sign-in"), {"next": destination})
    state = parse_qs(urlsplit(response.headers["Location"]).query)["state"][0]
    callback = client.get(
        reverse("wikimedia-callback"),
        {"code": "example-code", "state": state, "next": "//example.org/"},
    )
    assert callback.status_code == 302
    assert callback.headers["Location"] == expected
