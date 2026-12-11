# ArticleGap architecture

ArticleGap starts as a single Django application. The CLI and results page share the same gap-finding service. Django serves the first results page, and Vue with Wikimedia Codex later uses the same run data for the interactive interface.

## Component boundaries

| Component | Responsibility |
| --- | --- |
| `config/` | Django settings, URL routing and WSGI entry point. Development and tests use SQLite, with an in-memory database in tests. |
| `gaps/sources/` | One client per Wikimedia service behind a typed interface. Adapters translate API responses into application data and own batching, continuation, timeouts, retries and request etiquette. Unit tests use fakes or fixtures. |
| `gaps/` application services | Obtain assessments, resolve candidates and check target-language links. The command, web views and future background worker call these services. |
| `gaps/ranking.py` | Pure ranking functions that return the order and the inputs or score parts needed to explain it. M1 sorts by importance, then quality, with a stable tie-breaker. M2 adds pageviews and configurable weights. |
| Django models | Store run inputs, ranked results and work-list state. Reopening a saved run reads its stored results. |

## From WikiProject to ranked gaps

1. Read English WikiProject assessments through `AssessmentSource`. `WP1Client` streams one project at a time and yields each main-namespace article title with its quality and importance labels. See the [source decision](decisions.md).
2. `gaps.discovery.find_gaps()` validates the target Wikipedia code and asks the Action API for canonical pages, target-language links and the disambiguation property. It skips disambiguation pages, missing pages, circular redirects and targets outside the English article namespace. Assessed lists follow the same gap rule as other articles.
3. A candidate is a gap when the canonical page has no link to the target edition after all response fragments have been read. Deduplicate by English page ID. When both a redirect and its canonical title have assessments, prefer the canonical assessment. Otherwise retain the first assessment for that page from the source. An upstream failure or unexplained missing response aborts the check.
4. `gaps.ranking.rank_gaps()` orders candidates by importance (Top, High, Mid, Low), then quality (FA and FL share the featured tier, followed by A, GA, B, C, Start, Stub, and List). Unknown and unrecognised labels fall below known ones on their scale. Ties use the case-folded title, then page ID. Each result includes both score parts and its rank. [Wikipedia assessment scales](https://en.wikipedia.org/wiki/WikiProject#WikiProjects_and_assessments_of_article_importance_and_quality)

Use a descriptive Wikimedia User-Agent with a contact address. Keep request concurrency bounded and have the Action API client handle `maxlag` and continuation. Cover redirects, disambiguation pages, lists and failed lookups with fixtures.

`gaps.sources.mediawiki.MediaWikiClient` implements the `ActionAPI` interface. `iter_query()` streams whole response objects for list and generator queries. `iter_title_query()` does the same for batches of up to 50 titles and finishes each batch's continuation before starting the next. Callers aggregate fragments for a page when a property spans responses. Requests are sequential within each iterator and carry a project contact URL and `maxlag=5`. Transient failures have up to three attempts. If Wikimedia asks for a pause longer than 60 seconds, the client raises so the job can be retried later. [API etiquette](https://www.mediawiki.org/wiki/API:Etiquette) · [Continuation](https://www.mediawiki.org/wiki/API:Continue)

## Pageviews

`PageviewsClient.get_views()` fetches daily user pageviews across all access methods for a canonical English Wikipedia title. The start and end dates are inclusive, using completed UTC days from 2015-07-01 onward. It reports the total observed views and how many days had data. A zero count is a valid observation. A 404 or empty response has no observed total because Wikimedia uses 404 for both zero traffic and unavailable data. [Page view analytics](https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/reference/page-views.html) · [Data availability](https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/documentation/troubleshooting.html)

The client uses Django's default cache, keyed by the title and exact date window. Complete windows are cached for 24 hours. Partial or empty windows are cached for five minutes so delayed data can be picked up. Malformed responses and request failures are surfaced to the caller.

## Saved runs and work lists

`Project` identifies an English WikiProject. `Article` identifies a canonical English page. A `GapRun` records the project, target language, timestamp, ranking parameters and progress. Its `GapItem` rows capture article identity, rank and score parts. When M2 moves runs into the background, persist progress at batch boundaries so retries can resume and write each run/article result once. Publish the completed ranking together so a reopened run sees one consistent result.

In M3, a `WorkList` references a completed run and `WorkItem` tracks the editor and state for a selected article. Claims must be atomic. A publication check verifies the target-language link before marking an item published. M5 adds `Snapshot` for comparisons over time.

## Toolforge

Confirm the supported database, job runner, WSGI hosting and OAuth setup from the current Toolforge documentation before deployment. Keep the gap-finding service callable without an HTTP request so the same code can run inside a worker.
