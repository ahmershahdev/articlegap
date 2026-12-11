import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from http.client import HTTPException
from time import sleep
from typing import Protocol
from urllib.parse import quote, urlencode
from urllib.request import Request

from .http import USER_AGENT, HTTPTransport, send, send_with_retries

WP1_PROJECTS_URL = "https://api.wp1.openzim.org/v1/projects"
PAGE_SIZE = 500


def project_identifier(project: str) -> str:
    return project.strip().replace(" ", "_")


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
        transport: HTTPTransport = send,
        wait: Callable[[float], None] = sleep,
    ) -> None:
        self._transport = transport
        self._wait = wait

    def iter_assessments(self, project: str) -> Iterator[Assessment]:
        project_id = project_identifier(project)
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
        try:
            response = send_with_retries(request, self._transport, self._wait)
        except (OSError, HTTPException) as error:
            raise WP1Error("WP1 request failed.") from error
        if response.status == 200:
            return response.body
        if response.status == 404:
            raise ProjectNotFound(f"WP1 does not track a project named {project!r}.")
        raise WP1Error(f"WP1 returned HTTP {response.status}.")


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
