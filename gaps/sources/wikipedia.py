import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Protocol, cast
from unicodedata import normalize
from urllib.parse import urlsplit

from .mediawiki import QUERY_BATCH_SIZE, ActionAPI, MediaWikiError, QueryResponse


@dataclass(frozen=True)
class WikipediaArticle:
    page_id: int
    title: str
    is_disambiguation: bool
    target_title: str | None

    @property
    def has_target_link(self) -> bool:
        return self.target_title is not None


@dataclass(frozen=True)
class ArticleMetadata:
    length_bytes: int | None
    categories: frozenset[str]


def category_key(title: str) -> str:
    key = " ".join(normalize("NFC", title).replace("_", " ").casefold().split())
    return key.removeprefix("category:").strip()


class ArticleSource(Protocol):
    def target_language(self, language: str) -> str: ...

    def lookup(
        self, titles: Iterable[str], language: str
    ) -> dict[str, WikipediaArticle | None]: ...


class PublicationSource(Protocol):
    def publication_links(
        self, page_ids: Iterable[int], language: str
    ) -> dict[int, str]: ...


class UnsupportedLanguage(ValueError):
    pass


def normalize_target_language(language: str) -> str:
    code = language.strip().lower()
    if code == "en" or not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", code):
        raise UnsupportedLanguage(
            f"Use a target Wikipedia language code such as 'ur', got {language!r}."
        )
    return code


class EnglishWikipedia:
    def __init__(self, api: ActionAPI) -> None:
        self._api = api

    def article_metadata(self, page_ids: Iterable[int]) -> dict[int, ArticleMetadata]:
        wanted = dict.fromkeys(page_ids)
        if not wanted:
            return {}
        if len(wanted) > QUERY_BATCH_SIZE or any(page_id < 1 for page_id in wanted):
            raise ValueError("Request up to 50 valid English Wikipedia page IDs.")

        params = {
            "pageids": "|".join(map(str, wanted)),
            "prop": "info|categories",
            "clshow": "!hidden",
            "cllimit": "max",
        }
        lengths: dict[int, int | None] = {}
        categories: dict[int, set[str]] = {}
        for response in self._api.iter_query(params):
            query = _object(response.get("query", {}), "metadata query")
            for row in _objects(query.get("pages", []), "pages"):
                page_id = row.get("pageid")
                if type(page_id) is not int or page_id not in wanted:
                    raise MediaWikiError(
                        "Wikipedia returned an unexpected page ID in the metadata query."
                    )
                if (
                    row.get("missing") is True
                    or row.get("redirect") is True
                    or row.get("ns", 0) != 0
                ):
                    lengths[page_id] = None
                    continue
                if "length" in row:
                    length = row["length"]
                    if type(length) is not int or length < 0:
                        raise MediaWikiError(
                            f"Wikipedia returned an invalid article length for page {page_id}."
                        )
                    lengths.setdefault(page_id, length)
                for category in _objects(
                    row.get("categories", []), "article categories"
                ):
                    key = category_key(_text(category, "title"))
                    if not key:
                        raise MediaWikiError(
                            f"Wikipedia returned an empty category for page {page_id}."
                        )
                    categories.setdefault(page_id, set()).add(key)

        if wanted.keys() - lengths.keys():
            raise MediaWikiError("Wikipedia omitted metadata for a requested page.")
        return {
            page_id: ArticleMetadata(
                length,
                frozenset(categories.get(page_id, ()))
                if length is not None
                else frozenset(),
            )
            for page_id, length in lengths.items()
        }

    def target_language(self, language: str) -> str:
        code = normalize_target_language(language)
        for response in self._api.iter_query(
            {"meta": "siteinfo", "siprop": "interwikimap", "sifilteriw": "local"}
        ):
            query = _object(response.get("query"), "site information")
            for site in _objects(query.get("interwikimap"), "interwiki map"):
                if site.get("prefix") != code:
                    continue
                url = site.get("url")
                if (
                    isinstance(site.get("language"), str)
                    and isinstance(url, str)
                    and urlsplit(url).hostname == f"{code}.wikipedia.org"
                    and "deprecated" not in site
                ):
                    return code
        raise UnsupportedLanguage(
            f"No target Wikipedia edition with the code {code!r}."
        )

    def lookup(
        self, titles: Iterable[str], language: str
    ) -> dict[str, WikipediaArticle | None]:
        requested = tuple(dict.fromkeys(titles))
        params = {
            "redirects": "1",
            "prop": "langlinks|pageprops",
            "ppprop": "disambiguation",
            "lllang": language,
            "lllimit": "50",
        }
        aliases: dict[str, str] = {}
        pages: dict[str, WikipediaArticle | None] = {}
        for response in self._api.iter_title_query(requested, params):
            query = _object(response.get("query", {}), "title query")
            for field in ("normalized", "redirects"):
                for mapping in _objects(query.get(field, []), field):
                    source = _text(mapping, "from")
                    target = _text(mapping, "to")
                    if aliases.setdefault(source, target) != target:
                        raise MediaWikiError(
                            f"Wikipedia returned conflicting aliases for {source!r}."
                        )
            for entry in _objects(query.get("interwiki", []), "interwiki titles"):
                pages.setdefault(_text(entry, "title"), None)
            for row in _objects(query.get("pages", []), "pages"):
                title = _text(row, "title")
                article = _article(row, title, language)
                if previous := pages.get(title):
                    if article is None or article.page_id != previous.page_id:
                        raise MediaWikiError(
                            f"Wikipedia returned conflicting pages for {title!r}."
                        )
                    article = replace(
                        article,
                        is_disambiguation=previous.is_disambiguation
                        or article.is_disambiguation,
                        target_title=previous.target_title or article.target_title,
                    )
                pages[title] = article

        return {title: _resolved_article(title, aliases, pages) for title in requested}

    def publication_links(
        self, page_ids: Iterable[int], language: str
    ) -> dict[int, str]:
        wanted = dict.fromkeys(page_ids)
        if not wanted:
            return {}
        if len(wanted) > QUERY_BATCH_SIZE or any(page_id < 1 for page_id in wanted):
            raise ValueError("Request up to 50 valid English Wikipedia page IDs.")

        params = {
            "pageids": "|".join(map(str, wanted)),
            "prop": "info|langlinks|pageprops",
            "ppprop": "disambiguation",
            "lllang": language,
            "lllimit": "50",
        }
        seen: set[int] = set()
        excluded: set[int] = set()
        links: dict[int, str] = {}
        for response in self._api.iter_query(params):
            query = _object(response.get("query", {}), "publication query")
            for row in _objects(query.get("pages", []), "pages"):
                page_id = row.get("pageid")
                if type(page_id) is not int or page_id not in wanted:
                    raise MediaWikiError(
                        "Wikipedia returned an unexpected page ID in the publication query."
                    )
                seen.add(page_id)
                if row.get("missing") is True:
                    excluded.add(page_id)
                    continue
                article = _article(row, _text(row, "title"), language)
                if article is None or article.is_disambiguation:
                    excluded.add(page_id)
                elif article.target_title is not None:
                    if (
                        links.setdefault(page_id, article.target_title)
                        != article.target_title
                    ):
                        raise MediaWikiError(
                            f"Wikipedia returned conflicting language links for page {page_id}."
                        )

        if wanted.keys() - seen:
            raise MediaWikiError(
                "Wikipedia omitted a requested page in the publication query."
            )
        return {
            page_id: title
            for page_id, title in links.items()
            if page_id not in excluded
        }


def _resolved_article(
    title: str, aliases: dict[str, str], pages: dict[str, WikipediaArticle | None]
) -> WikipediaArticle | None:
    visited: set[str] = set()
    while title in aliases:
        if title in visited:
            return None
        visited.add(title)
        title = aliases[title]
    if title not in pages:
        raise MediaWikiError(f"Wikipedia omitted the requested page {title!r}.")
    return pages[title]


def _article(row: QueryResponse, title: str, language: str) -> WikipediaArticle | None:
    if row.get("missing") is True or row.get("invalid") is True:
        return None
    namespace = row.get("ns")
    if type(namespace) is not int:
        raise MediaWikiError(f"Wikipedia omitted the namespace for {title!r}.")
    if namespace != 0 or row.get("redirect") is True:
        return None
    page_id = row.get("pageid")
    if type(page_id) is not int or page_id <= 0:
        raise MediaWikiError(f"Wikipedia omitted the page ID for {title!r}.")
    properties = _object(row.get("pageprops", {}), "page properties")
    links = _objects(row.get("langlinks", []), "language links")
    return WikipediaArticle(
        page_id=page_id,
        title=title,
        is_disambiguation="disambiguation" in properties,
        target_title=next(
            (_text(link, "title") for link in links if _text(link, "lang") == language),
            None,
        ),
    )


def _object(value: object, field: str) -> QueryResponse:
    if not isinstance(value, dict):
        raise MediaWikiError(f"Wikipedia returned invalid {field}.")
    return cast(QueryResponse, value)


def _objects(value: object, field: str) -> Iterable[QueryResponse]:
    if not isinstance(value, list):
        raise MediaWikiError(f"Wikipedia returned invalid {field}.")
    return (_object(item, field) for item in value)


def _text(row: QueryResponse, field: str) -> str:
    value = row.get(field)
    if not isinstance(value, str) or not value:
        raise MediaWikiError(f"Wikipedia omitted {field!r} from a query result.")
    return value
