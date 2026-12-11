import json
import re
from base64 import urlsafe_b64encode
from dataclasses import dataclass
from functools import partial
from hashlib import sha256
from http.client import HTTPException
from typing import cast
from urllib.parse import urlencode
from urllib.request import Request

from .http import USER_AGENT, HTTPTransport, send

OAUTH_ROOT = "https://meta.wikimedia.org/w/rest.php/oauth2"
IDENTITY_SCOPE = "mwoauth-authonly"


class WikimediaOAuthError(Exception):
    pass


@dataclass(frozen=True)
class WikimediaIdentity:
    user_id: int
    username: str


class WikimediaOAuth:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        *,
        transport: HTTPTransport = partial(send, follow_redirects=False),
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri
        self._transport = transport

    def authorization_url(self, state: str, verifier: str) -> str:
        digest = sha256(verifier.encode("ascii")).digest()
        challenge = urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        query = urlencode(
            {
                "response_type": "code",
                "client_id": self._client_id,
                "redirect_uri": self._redirect_uri,
                "scope": IDENTITY_SCOPE,
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
        return f"{OAUTH_ROOT}/authorize?{query}"

    def identity(self, code: str, verifier: str) -> WikimediaIdentity:
        body = urlencode(
            {
                "grant_type": "authorization_code",
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "redirect_uri": self._redirect_uri,
                "code": code,
                "code_verifier": verifier,
            }
        ).encode("ascii")
        token = self._json(
            Request(
                f"{OAUTH_ROOT}/access_token",
                data=body,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        )
        access_token = token.get("access_token")
        token_type = token.get("token_type")
        if (
            not isinstance(access_token, str)
            or not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", access_token)
            or not isinstance(token_type, str)
            or token_type.lower() != "bearer"
            or token.get("scope", IDENTITY_SCOPE) != IDENTITY_SCOPE
        ):
            raise WikimediaOAuthError("Wikimedia returned an unexpected access token.")

        profile_request = Request(f"{OAUTH_ROOT}/resource/profile")
        profile_request.add_unredirected_header(
            "Authorization", f"Bearer {access_token}"
        )
        profile = self._json(profile_request)
        subject = profile.get("sub")
        if isinstance(subject, str) and re.fullmatch(r"[0-9]{1,19}", subject):
            subject = int(subject)
        username = profile.get("username")
        if type(subject) is not int or not 0 < subject <= 2**63 - 1:
            raise WikimediaOAuthError("Wikimedia returned an invalid account ID.")
        if not isinstance(username, str) or not username.strip() or len(username) > 255:
            raise WikimediaOAuthError("Wikimedia returned an invalid username.")
        return WikimediaIdentity(subject, username)

    def _json(self, request: Request) -> dict[str, object]:
        request.add_header("User-Agent", USER_AGENT)
        request.add_header("Accept", "application/json")
        try:
            response = self._transport(request, 15)
        except (OSError, HTTPException) as error:
            raise WikimediaOAuthError("Could not reach Wikimedia sign-in.") from error
        if response.status != 200:
            raise WikimediaOAuthError("Wikimedia could not verify the sign-in.")
        try:
            value: object = json.loads(response.body)
        except ValueError as error:
            raise WikimediaOAuthError(
                "Wikimedia returned an invalid sign-in response."
            ) from error
        if not isinstance(value, dict) or "error" in value:
            raise WikimediaOAuthError("Wikimedia returned an invalid sign-in response.")
        return cast(dict[str, object], value)
