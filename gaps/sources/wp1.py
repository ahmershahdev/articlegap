import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from http.client import HTTPException
from time import sleep
from typing import Protocol
from urllib.parse import quote, urlencode
from urllib.request import Request

from .http import (
    MAX_RETRY_DELAY,
    RETRYABLE_HTTP_STATUSES,
    USER_AGENT,
    HTTPResponse,
    retry_after_seconds,
    send,
)

WP1_PROJECTS_URL = "https://api.wp1.openzim.org/v1/projects"
PAGE_SIZE = 500


@dataclass(frozen=True)
class Assessment:
    title: str
    importance: str
    quality: str


class AssessmentSource(Protocol):
    def iter_assessments(self, project: str) -> Iterator[Assessment]: ...


class WP1Error(Exception):
    pass


class ProjectNotFound(WP1Error):
    pass


class WP1Client:
    def __init__(
        self,
        *,
        transport: Callable[[Request, float], HTTPResponse] = send,
        wait: Callable[[float], None] = sleep,
    ) -> None:
        self._transport = transport
        self._wait = wait

    def iter_assessments(self, project: str) -> Iterator[Assessment]:
        project_id = project.strip().replace(" ", "_")
        if not project_id or project_id in {".", ".."} or "/" in project_id:
            raise ValueError("Provide a WP1 project identifier, such as Pakistan.")
        url = f"{WP1_PROJECTS_URL}/{quote(project_id, safe='')}/articles"
        page = 1
        seen_titles: set[str] = set()
        while True:
            query = urlencode({"page": page, "numRows": PAGE_SIZE})
            request = Request(
                f"{url}?{query}",
                headers={"Accept": "application/json", "User-Agent": USER_AGENT},
            )
            result = self._fetch(request, project_id)
            rows, total_pages = _article_page(result, page)
            for row in rows:
                assessment = _assessment(row)
                if assessment is not None and assessment.title not in seen_titles:
                    seen_titles.add(assessment.title)
                    yield assessment
            if page >= total_pages:
                return
            page += 1

    def _fetch(self, request: Request, project: str) -> bytes:
        attempt = 1
        while True:
            retry_after = None
            try:
                response = self._transport(request, 15)
            except (OSError, HTTPException) as cause:
                error = WP1Error("WP1 request failed.")
                error.__cause__ = cause
            else:
                if response.status == 200:
                    return response.body
                if response.status == 404:
                    raise ProjectNotFound(
                        f"WP1 does not track a project named {project!r}."
                    )
                error = WP1Error(f"WP1 returned HTTP {response.status}.")
                if response.status not in RETRYABLE_HTTP_STATUSES:
                    raise error
                retry_after = response.retry_after
            if attempt == 3:
                raise error
            wait_seconds = max(2 ** (attempt - 1), retry_after_seconds(retry_after))
            if wait_seconds > MAX_RETRY_DELAY:
                raise error
            self._wait(wait_seconds)
            attempt += 1


def _article_page(body: bytes, page: int) -> tuple[list[object], int]:
    try:
        payload: object = json.loads(body)
    except ValueError as error:
        raise WP1Error("WP1 returned invalid JSON.") from error
    if not isinstance(payload, dict):
        raise WP1Error("WP1 returned an invalid article page.")
    rows = payload.get("articles")
    pagination = payload.get("pagination")
    if not isinstance(rows, list) or not isinstance(pagination, dict):
        raise WP1Error("WP1 returned an invalid article page.")
    current = pagination.get("page")
    total = pagination.get("total_pages")
    if str(current) != str(page) or type(total) is not int or total < 0:
        raise WP1Error("WP1 returned invalid pagination.")
    if (page > total and rows) or (page < total and not rows):
        raise WP1Error("WP1 returned an inconsistent article page.")
    return rows, total


def _assessment(row: object) -> Assessment | None:
    if not isinstance(row, dict):
        raise WP1Error("WP1 returned an invalid assessment row.")
    talk = row.get("article_talk")
    if not isinstance(talk, str) or not talk.strip():
        raise WP1Error("WP1 returned an assessment without a talk page title.")
    if not talk.startswith("Talk:"):
        return None
    title, importance, quality = (
        row.get("article"),
        row.get("importance"),
        row.get("quality"),
    )
    if (
        not isinstance(title, str)
        or not isinstance(importance, str)
        or not isinstance(quality, str)
    ):
        raise WP1Error("WP1 returned an assessment without a title or rating.")
    if not all(value.strip() for value in (title, importance, quality)):
        raise WP1Error("WP1 returned an assessment with a blank title or rating.")
    return Assessment(title, importance, quality)
