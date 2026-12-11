from collections.abc import Iterable, Iterator

import pytest

from gaps.discovery import GapCandidate, find_gaps
from gaps.sources.mediawiki import MediaWikiError, QueryParams, QueryResponse
from gaps.sources.wikipedia import EnglishWikipedia, UnsupportedLanguage
from gaps.sources.wp1 import Assessment


class FakeAssessments:
    def __init__(self, *ratings: Assessment) -> None:
        self.ratings = ratings

    def iter_assessments(self, project: str) -> Iterator[Assessment]:
        assert project == "Pakistan"
        yield from self.ratings


class FakeActionAPI:
    def __init__(self, *responses: QueryResponse | MediaWikiError) -> None:
        self.responses = responses
        self.title_requests: list[tuple[tuple[str, ...], QueryParams]] = []
        self.lookup_count = 0

    def iter_query(self, params: QueryParams) -> Iterator[QueryResponse]:
        assert params == {
            "meta": "siteinfo",
            "siprop": "interwikimap",
            "sifilteriw": "local",
        }
        self.lookup_count += 1
        yield {
            "query": {
                "interwikimap": [
                    {
                        "prefix": "ur",
                        "language": "اردو",
                        "url": "https://ur.wikipedia.org/wiki/$1",
                    },
                    {
                        "prefix": "simple",
                        "language": "Simple English",
                        "url": "https://simple.wikipedia.org/wiki/$1",
                    },
                    {
                        "prefix": "commons",
                        "url": "https://commons.wikimedia.org/wiki/$1",
                    },
                    {
                        "prefix": "be-x-old",
                        "language": "Belarusian",
                        "url": "https://be-x-old.wikipedia.org/wiki/$1",
                        "deprecated": "be-tarask",
                    },
                ]
            }
        }

    def iter_title_query(
        self, titles: Iterable[str], params: QueryParams
    ) -> Iterator[QueryResponse]:
        self.title_requests.append((tuple(titles), params))
        for response in self.responses:
            if isinstance(response, MediaWikiError):
                raise response
            yield response


def page(page_id: int, title: str, **properties: object) -> QueryResponse:
    return {"pageid": page_id, "ns": 0, "title": title, **properties}


def gaps(api: FakeActionAPI, *titles: str) -> list[GapCandidate]:
    return find_gaps(
        "Pakistan",
        " UR ",
        assessments=FakeAssessments(
            *(Assessment(title, "Mid-Class", "B-Class") for title in titles)
        ),
        wikipedia=EnglishWikipedia(api),
    )


def test_lists_and_ordinary_articles_are_gaps_only_without_the_target_link() -> None:
    api = FakeActionAPI(
        {
            "query": {
                "pages": [
                    page(
                        1, "Article", langlinks=[{"lang": "fr", "title": "Un article"}]
                    ),
                    page(2, "List of mountains"),
                    page(
                        3,
                        "List of cities",
                        langlinks=[{"lang": "ur", "title": "شہروں کی فہرست"}],
                    ),
                    page(4, "Mercury", pageprops={"disambiguation": ""}),
                    page(5, "Wikipedia:Example", ns=4),
                    {"title": "Deleted", "ns": 0, "missing": True},
                    {"title": "Invalid", "ns": 0, "invalid": True},
                ]
            }
        }
    )
    titles = (
        "Article",
        "List of mountains",
        "List of cities",
        "Mercury",
        "Wikipedia:Example",
        "Deleted",
        "Invalid",
    )

    assert gaps(api, *titles) == [
        GapCandidate(1, "Article", "Mid-Class", "B-Class"),
        GapCandidate(2, "List of mountains", "Mid-Class", "B-Class"),
    ]
    assert api.title_requests == [
        (
            titles,
            {
                "redirects": "1",
                "prop": "langlinks|pageprops",
                "ppprop": "disambiguation",
                "lllang": "ur",
                "lllimit": "50",
            },
        )
    ]


def test_redirects_resolve_to_the_same_page_and_prefer_the_canonical_assessment() -> (
    None
):
    api = FakeActionAPI(
        {
            "query": {
                "normalized": [{"from": "old_title", "to": "Old title"}],
                "redirects": [
                    {"from": "Old title", "to": "Other redirect"},
                    {
                        "from": "Other redirect",
                        "to": "Canonical",
                        "tofragment": "Details",
                    },
                    {"from": "Linked alias", "to": "Linked"},
                    {"from": "Unrated target alias", "to": "Unrated target"},
                ],
                "pages": [
                    page(42, "Canonical"),
                    page(43, "Linked", langlinks=[{"lang": "ur", "title": "مضمون"}]),
                    page(44, "Unrated target"),
                ],
            }
        }
    )
    ratings = FakeAssessments(
        Assessment("old_title", "Top-Class", "A-Class"),
        Assessment("Other redirect", "Mid-Class", "C-Class"),
        Assessment("Canonical", "Low-Class", "Stub-Class"),
        Assessment("Linked alias", "High-Class", "Start-Class"),
        Assessment("Unrated target alias", "Mid-Class", "B-Class"),
    )

    assert find_gaps(
        "Pakistan", "ur", assessments=ratings, wikipedia=EnglishWikipedia(api)
    ) == [
        GapCandidate(42, "Canonical", "Low-Class", "Stub-Class"),
        GapCandidate(44, "Unrated target", "Mid-Class", "B-Class"),
    ]


def test_ignores_circular_broken_and_interwiki_redirects() -> None:
    api = FakeActionAPI(
        {
            "query": {
                "redirects": [
                    {"from": "Loop A", "to": "Loop B"},
                    {"from": "Loop B", "to": "Loop A"},
                    {"from": "Broken", "to": "Deleted"},
                    {"from": "Remote alias", "to": "wikt:remote"},
                ],
                "interwiki": [{"title": "wikt:remote", "iw": "wikt"}],
                "pages": [{"title": "Deleted", "ns": 0, "missing": True}],
            }
        }
    )
    assert gaps(api, "Loop A", "Broken", "Remote alias") == []


def test_reads_all_response_fragments_before_deciding_a_page_is_missing_a_link() -> (
    None
):
    api = FakeActionAPI(
        {
            "query": {
                "pages": [
                    page(1, "Linked"),
                    page(2, "Mercury"),
                    page(3, "Missing link"),
                ]
            },
            "continue": {"continue": "||", "llcontinue": "1|ur"},
        },
        {
            "query": {
                "pages": [
                    page(1, "Linked", langlinks=[{"lang": "ur", "title": "مضمون"}]),
                    page(2, "Mercury", pageprops={"disambiguation": ""}),
                ]
            }
        },
    )
    assert gaps(api, "Linked", "Mercury", "Missing link") == [
        GapCandidate(3, "Missing link", "Mid-Class", "B-Class")
    ]


@pytest.mark.parametrize(
    ("responses", "error"),
    [
        (({"query": {"pages": []}},), "omitted the requested page"),
        (
            ({"query": {"pages": [page(1, "Candidate", langlinks={})]}},),
            "invalid language links",
        ),
        (
            (
                {"query": {"pages": [page(1, "Candidate")]}},
                MediaWikiError("upstream unavailable"),
            ),
            "upstream unavailable",
        ),
    ],
)
def test_lookup_failures_do_not_produce_false_gaps(
    responses: tuple[QueryResponse | MediaWikiError, ...], error: str
) -> None:
    with pytest.raises(MediaWikiError, match=error):
        gaps(FakeActionAPI(*responses), "Candidate")


@pytest.mark.parametrize(
    "language", ["", "en", "not a code", "zzzz", "commons", "be-x-old"]
)
def test_rejects_unsupported_target_languages_before_fetching_pages(
    language: str,
) -> None:
    api = FakeActionAPI()
    with pytest.raises(UnsupportedLanguage):
        find_gaps(
            "Pakistan",
            language,
            assessments=FakeAssessments(),
            wikipedia=EnglishWikipedia(api),
        )
    assert api.title_requests == []


def test_accepts_non_iso_wikipedia_codes_and_skips_empty_title_lookups() -> None:
    api = FakeActionAPI()
    assert (
        find_gaps(
            "Pakistan",
            "simple",
            assessments=FakeAssessments(),
            wikipedia=EnglishWikipedia(api),
        )
        == []
    )
    assert api.lookup_count == 1
    assert api.title_requests == []
