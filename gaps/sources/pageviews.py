import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from hashlib import sha256
from http.client import HTTPException
from time import sleep
from typing import Protocol
from urllib.parse import quote
from urllib.request import Request

from django.core.cache import caches
from django.core.cache.backends.base import BaseCache

from .http import USER_AGENT, HTTPTransport, send, send_with_retries

PAGEVIEWS_URL = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article"
FIRST_AVAILABLE_DAY = date(2015, 7, 1)
COMPLETE_CACHE_TTL = 24 * 60 * 60
INCOMPLETE_CACHE_TTL = 5 * 60


@dataclass(frozen=True)
class PageviewStats:
    total_views: int | None
    observed_days: int
    requested_days: int


class PageviewsSource(Protocol):
    def get_views(self, title: str, start: date, end: date) -> PageviewStats: ...


class PageviewsError(Exception):
    pass


class PageviewsClient:
    def __init__(
        self,
        *,
        cache_backend: BaseCache | None = None,
        transport: HTTPTransport = send,
        wait: Callable[[float], None] = sleep,
    ) -> None:
        self._cache = caches["default"] if cache_backend is None else cache_backend
        self._transport = transport
        self._wait = wait

    def get_views(self, title: str, start: date, end: date) -> PageviewStats:
        article = title.strip().replace(" ", "_")
        if not article.strip("_") or article in {".", ".."}:
            raise ValueError("Provide a canonical English Wikipedia article title.")
        if start > end:
            raise ValueError("The start date must be on or before the end date.")
        if start < FIRST_AVAILABLE_DAY or end >= datetime.now(UTC).date():
            raise ValueError("Use completed UTC days on or after 2015-07-01.")

        encoded_title = quote(article, safe="")
        url = (
            f"{PAGEVIEWS_URL}/en.wikipedia.org/all-access/user/{encoded_title}"
            f"/daily/{start:%Y%m%d}00/{end:%Y%m%d}00"
        )
        key = f"pageviews:v1:{sha256(url.encode()).hexdigest()}"
        cached = self._cache.get(key)
        if isinstance(cached, PageviewStats):
            return cached

        request = Request(
            url, headers={"Accept": "application/json", "User-Agent": USER_AGENT}
        )
        counts = self._fetch(request, start, end)
        stats = PageviewStats(
            sum(counts.values()) if counts else None,
            len(counts),
            (end - start).days + 1,
        )
        ttl = (
            COMPLETE_CACHE_TTL
            if stats.observed_days == stats.requested_days
            else INCOMPLETE_CACHE_TTL
        )
        self._cache.set(key, stats, timeout=ttl)
        return stats

    def _fetch(self, request: Request, start: date, end: date) -> dict[date, int]:
        try:
            response = send_with_retries(request, self._transport, self._wait)
        except (OSError, HTTPException) as error:
            raise PageviewsError("Wikimedia Pageviews request failed.") from error
        if response.status == 404:
            return {}
        if response.status != 200:
            raise PageviewsError(
                f"Wikimedia Pageviews returned HTTP {response.status}."
            )
        return _daily_counts(response.body, start, end)


def _daily_counts(body: bytes, start: date, end: date) -> dict[date, int]:
    try:
        payload: object = json.loads(body)
    except ValueError as error:
        raise PageviewsError("Wikimedia Pageviews returned invalid JSON.") from error
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise PageviewsError("Wikimedia Pageviews returned no item list.")

    counts: dict[date, int] = {}
    for item in items:
        if not isinstance(item, dict):
            raise PageviewsError("Wikimedia Pageviews returned an invalid daily row.")
        day = _utc_day(item.get("timestamp"))
        views = item.get("views")
        if type(views) is not int or views < 0:
            raise PageviewsError("Wikimedia Pageviews returned an invalid view count.")
        if day in counts or not start <= day <= end:
            raise PageviewsError(
                "Wikimedia Pageviews returned a duplicate or out-of-window day."
            )
        counts[day] = views
    return counts


def _utc_day(value: object) -> date:
    if isinstance(value, str) and len(value) == 10 and value.endswith("00"):
        try:
            return date.fromisoformat(value[:8])
        except ValueError as error:
            raise PageviewsError(
                "Wikimedia Pageviews returned an invalid daily timestamp."
            ) from error
    raise PageviewsError("Wikimedia Pageviews returned an invalid daily timestamp.")
