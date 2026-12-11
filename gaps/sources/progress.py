import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from itertools import batched
from typing import Protocol
from unicodedata import category

from .mediawiki import (
    QUERY_BATCH_SIZE,
    MediaWikiAPIError,
    MediaWikiClient,
    MediaWikiError,
)
from .wikipedia import _object, _objects, _text

_BLOCKS = {
    "br",
    "div",
    "p",
    "li",
    "ul",
    "ol",
    "dl",
    "dt",
    "dd",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
}
_OMIT = {"style", "script", "table", "figure", "math", "sup", "nav"}
_OMIT_CLASSES = {"reflist", "references", "navbox", "metadata", "noprint"}
_VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


@dataclass(frozen=True)
class WikiRevision:
    page_id: int
    id: int
    parent_id: int
    local_user_id: int | None
    edited_at: datetime


class ProgressSource(Protocol):
    def local_accounts(self, central_ids: Iterable[int]) -> dict[int, int]: ...

    def revisions(
        self, title: str, start: datetime, end: datetime
    ) -> Iterable[WikiRevision] | None: ...

    def word_count(self, page_id: int, revision_id: int) -> int | None: ...


class ProgressWikipedia:
    def __init__(self, api: MediaWikiClient) -> None:
        self._api = api

    @classmethod
    def for_language(cls, language: str) -> ProgressWikipedia:
        if not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", language):
            raise ValueError("Invalid Wikipedia language code.")
        return cls(MediaWikiClient(f"https://{language}.wikipedia.org/w/api.php"))

    def local_accounts(self, central_ids: Iterable[int]) -> dict[int, int]:
        local: dict[int, int] = {}
        for batch in batched(dict.fromkeys(central_ids), QUERY_BATCH_SIZE):
            seen: set[int] = set()
            for reply in self._api.iter_query(
                {
                    "list": "globalusers",
                    "guscentralids": "|".join(map(str, batch)),
                    "gusprop": "localinfo",
                }
            ):
                query = _object(reply.get("query"), "global user query")
                for row in _objects(query.get("globalusers"), "global users"):
                    central_id = _int(row.get("centralid"))
                    if central_id not in batch or central_id in seen:
                        raise MediaWikiError(
                            "Unexpected central user ID in the global user query."
                        )
                    seen.add(central_id)
                    if row.get("missing") is True:
                        continue
                    info = _object(row.get("localinfo"), "local user information")
                    if info.get("attached") is True and info.get("localid") is not None:
                        local[central_id] = _int(info["localid"])
            if seen != set(batch):
                raise MediaWikiError("Wikipedia omitted a requested global user.")
        if len(set(local.values())) != len(local):
            raise MediaWikiError(
                "Wikipedia attached one local account to multiple global users."
            )
        return local

    def revisions(
        self, title: str, start: datetime, end: datetime
    ) -> Iterable[WikiRevision] | None:
        revisions: dict[int, WikiRevision] = {}
        page_id = None
        for reply in self._api.iter_title_query(
            [title],
            {
                "prop": "revisions",
                "redirects": "1",
                "rvprop": "ids|timestamp|userid",
                "rvdir": "newer",
                "rvstart": start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "rvend": end.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "rvlimit": str(QUERY_BATCH_SIZE),
            },
        ):
            query = _object(reply.get("query", {}), "revision query")
            for page in _objects(query.get("pages", []), "revision pages"):
                if (
                    page.get("missing") is True
                    or page.get("invalid") is True
                    or page.get("ns") != 0
                ):
                    return None
                current_id = _int(page.get("pageid"))
                if page_id is not None and page_id != current_id:
                    raise MediaWikiError(
                        "The target page changed during the revision query."
                    )
                page_id = current_id
                for row in _objects(page.get("revisions", []), "revisions"):
                    revision = _revision(page_id, row)
                    if revisions.setdefault(revision.id, revision) != revision:
                        raise MediaWikiError(
                            "Wikipedia returned conflicting revision details."
                        )
        return revisions.values() if page_id is not None else None

    def word_count(self, page_id: int, revision_id: int) -> int | None:
        if revision_id == 0:
            return 0
        try:
            result = self._api.parse_revision(revision_id)
        except MediaWikiAPIError as error:
            if error.code in {"nosuchrevid", "missingrev", "permissiondenied"}:
                return None
            raise
        parsed = _object(result.get("parse"), "parsed revision")
        if _int(parsed.get("revid")) != revision_id:
            raise MediaWikiError("Wikipedia returned the wrong parsed revision.")
        if _int(parsed.get("pageid")) != page_id:
            return None
        html = parsed.get("text")
        if not isinstance(html, str):
            raise MediaWikiError("Wikipedia omitted the parsed revision text.")
        return count_words(html)


def _int(value: object, *, minimum: int = 1) -> int:
    if type(value) is not int or value < minimum:
        raise MediaWikiError("Wikipedia returned an invalid revision or user ID.")
    return value


def _revision(page_id: int, row: dict[str, object]) -> WikiRevision:
    try:
        edited_at = datetime.fromisoformat(_text(row, "timestamp"))
    except ValueError as error:
        raise MediaWikiError(
            "Wikipedia returned an invalid revision timestamp."
        ) from error
    if edited_at.tzinfo is None:
        raise MediaWikiError(
            "Wikipedia returned a revision timestamp without a timezone."
        )
    author = (
        None if row.get("userhidden") is True else _int(row.get("userid"), minimum=0)
    )
    return WikiRevision(
        page_id,
        _int(row.get("revid")),
        _int(row.get("parentid"), minimum=0),
        author,
        edited_at,
    )


class _ArticleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.omitted: str | None = None
        self.depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == self.omitted:
            self.depth += 1
        elif self.omitted is None:
            classes = (dict(attrs).get("class") or "").split()
            if tag not in _VOID and (
                tag in _OMIT or _OMIT_CLASSES.intersection(classes)
            ):
                self.omitted = tag
                self.depth = 1
            elif tag in _BLOCKS:
                self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == self.omitted:
            self.depth -= 1
            if self.depth == 0:
                self.omitted = None
        elif self.omitted is None and tag in _BLOCKS:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self.omitted is None:
            self.parts.append(data)


def count_words(html: str) -> int:
    parser = _ArticleText()
    parser.feed(html)
    parser.close()
    count = 0
    in_word = False
    for char in "".join(parser.parts):
        if char.isalnum():
            count += not in_word
            in_word = True
        elif char not in "'\u2019\u200c\u200d" and not category(char).startswith("M"):
            in_word = False
    return count
