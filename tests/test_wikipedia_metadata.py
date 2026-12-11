import json
from collections import deque
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from gaps.sources.http import HTTPResponse
from gaps.sources.mediawiki import MediaWikiClient, MediaWikiError
from gaps.sources.wikipedia import ArticleMetadata, EnglishWikipedia


def test_metadata_merges_continued_categories_and_preserves_explicitly_missing_pages() -> (
    None
):
    first = {
        "continue": {"continue": "||", "clcontinue": "5|Next"},
        "query": {
            "pages": [
                {
                    "pageid": 5,
                    "ns": 0,
                    "length": 1024,
                    "categories": [{"title": "Category:First"}],
                },
                {"pageid": 6, "missing": True},
            ]
        },
    }
    next_page = {
        "query": {
            "pages": [
                {
                    "pageid": 5,
                    "ns": 0,
                    "categories": [
                        {"title": "Category:First"},
                        {"title": "Category:Next"},
                    ],
                },
            ]
        }
    }
    responses = deque([first, next_page])
    requests: list[dict[str, list[str]]] = []

    def transport(request: Request, timeout: float) -> HTTPResponse:
        requests.append(parse_qs(urlsplit(request.full_url).query))
        return HTTPResponse(200, json.dumps(responses.popleft()).encode())

    metadata = EnglishWikipedia(MediaWikiClient(transport=transport)).article_metadata(
        [5, 6]
    )

    assert metadata == {
        5: ArticleMetadata(1024, frozenset({"first", "next"})),
        6: ArticleMetadata(None, frozenset()),
    }
    assert requests[0]["pageids"] == ["5|6"]
    assert requests[0]["clshow"] == ["!hidden"]
    assert requests[0]["prop"] == ["info|categories"]
    assert requests[1]["clcontinue"] == ["5|Next"]


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([], "omitted metadata"),
        ([{"pageid": 2, "length": 999}], "unexpected page ID"),
        ([{"pageid": 1, "length": -1}], "invalid article length"),
    ],
)
def test_invalid_metadata_fails_the_lookup(
    rows: list[dict[str, int]], message: str
) -> None:
    def transport(request: Request, timeout: float) -> HTTPResponse:
        return HTTPResponse(200, json.dumps({"query": {"pages": rows}}).encode())

    with pytest.raises(MediaWikiError, match=message):
        EnglishWikipedia(MediaWikiClient(transport=transport)).article_metadata([1])
