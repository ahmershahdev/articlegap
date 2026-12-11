# ArticleGap architecture

ArticleGap starts as a single Django application. The CLI and results page share the same gap-finding service. Django serves the first results page, and Vue with Wikimedia Codex later uses the same run data for the interactive interface.

## Component boundaries

| Component | Responsibility |
| --- | --- |
| `config/` | Django settings, URL routing and WSGI entry point. Development and tests use SQLite, with an in-memory database in tests. |
| `accounts/` | Wikimedia sign-in, Django sessions and local accounts keyed by Wikimedia central ID. |
| `gaps/sources/` | One client per Wikimedia service behind a typed interface. Adapters translate API responses into application data and own batching, continuation, timeouts, retries and request etiquette. Unit tests use fakes or fixtures. |
| `gaps/` application services | Obtain assessments, resolve candidates and check target-language links. The foreground command and background worker use the same discovery and ranking code. |
| `gaps/ranking.py` | Pure ranking functions that return each weighted contribution, total score, and rank. |
| `frontend/` | Builds the Vue and Wikimedia Codex table enhancement for Django staticfiles. The server-rendered table supplies the same data and works independently of the bundle. |
| Django models | Store run inputs, ranked results and work-list state. Reopening a saved run reads its stored results. |

## From WikiProject to ranked gaps

1. Read English WikiProject assessments through `AssessmentSource`. `WP1Client` streams one project at a time and yields each main-namespace article title with its quality and importance labels. See the [source decision](decisions.md).
2. `gaps.discovery.find_gaps()` validates the target Wikipedia code and asks the Action API for canonical pages, target-language links and the disambiguation property. It skips disambiguation pages, missing pages, circular redirects and targets outside the English article namespace. Assessed lists follow the same gap rule as other articles.
3. A candidate is a gap when the canonical page has no link to the target edition after all response fragments have been read. Deduplicate by English page ID. When both a redirect and its canonical title have assessments, prefer the canonical assessment. Otherwise retain the first assessment for that page from the source. An upstream failure or unexplained missing response aborts the check.
4. The shared service fetches pageviews for gap candidates when the pageview weight is positive. `gaps.ranking.rank_gaps()` sums the three contributions and orders candidates by descending total, then case-folded title and page ID. The CLI and results page expose the same score parts.

Use a descriptive Wikimedia User-Agent with a contact address. Keep request concurrency bounded and have the Action API client handle `maxlag` and continuation. Cover redirects, disambiguation pages, lists and failed lookups with fixtures.

`gaps.sources.mediawiki.MediaWikiClient` implements the `ActionAPI` interface. `iter_query()` streams whole response objects for list and generator queries. `iter_title_query()` does the same for batches of up to 50 titles and finishes each batch's continuation before starting the next. Callers aggregate fragments for a page when a property spans responses. Requests are sequential within each iterator and carry a project contact URL and `maxlag=5`. Transient failures have up to three attempts. If Wikimedia asks for a pause longer than 60 seconds, the client raises so the job can be retried later. [API etiquette](https://www.mediawiki.org/wiki/API:Etiquette) · [Continuation](https://www.mediawiki.org/wiki/API:Continue)

## Pageviews

`PageviewsClient.get_views()` fetches daily user pageviews across all access methods for a canonical English Wikipedia title. The start and end dates are inclusive, using completed UTC days from 2015-07-01 onward. It reports the total observed views and how many days had data. A zero count is a valid observation. A 404 or empty response has no observed total because Wikimedia uses 404 for both zero traffic and unavailable data. [Page view analytics](https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/reference/page-views.html) · [Data availability](https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/documentation/troubleshooting.html)

The client uses Django's default cache, keyed by the title and exact date window. Complete windows are cached for 24 hours. Partial or empty windows are cached for five minutes so delayed data can be picked up. Malformed responses and request failures are surfaced to the caller.

## Weighted scoring

Weights are whole numbers from 0 to 100, with at least one positive weight. Each weight sets the maximum points for one component. Defaults are 50 for importance, 30 for quality, and 20 for pageviews. The total is the sum of the three displayed contributions, each rounded to two decimal places.

| Component | Fraction of its weight |
| --- | --- |
| Importance | Top, High, Mid, and Low use 4/4, 3/4, 2/4, and 1/4. Unknown labels earn zero points. |
| Quality | FA and FL use 8/8, then A, GA, B, C, Start, Stub, and List use 7/8 down to 1/8. Unknown labels earn zero points. |
| Pageviews | `log10(1 + min(observed_views, 99999)) / 5` compresses the difference between high- and low-traffic articles. The service uses 30 UTC days ending two days ago to allow for reporting lag. |

If Pageviews returns partial data, the score uses the observed total and the results show its coverage. If no total is available, the component earns zero points and the results label the count unavailable. Setting the pageview weight to zero skips Pageviews requests. [Wikipedia assessment scales](https://en.wikipedia.org/wiki/WikiProject#WikiProjects_and_assessments_of_article_importance_and_quality)

## Saved runs and work lists

`GapRun` stores the project identifier, target language, date window, weights, status and progress. A `GapItem` stores each canonical page and its assessment, Pageviews result, rank and score parts. The worker commits discovery as one checkpoint, saves each completed Pageviews lookup and publishes the entire ranking in one transaction. Reopening a completed run reads only the database.

The web form queues runs and redirects to a saved status URL. `process_gap_runs` claims eligible rows with a five-minute lease and renews it before upstream requests and writes. A replacement worker can claim an expired lease. Canceling a queued or running row revokes the lease. Retry and resume requeue failed and canceled rows, respectively, with their saved parameters and checkpoints. An interrupted discovery phase restarts from the beginning. Metadata and Pageviews work continue from the next unchecked article.

The worker stores article length in bytes and visible English Wikipedia category memberships for batches of up to 50 canonical page IDs. It follows category continuation and commits each batch together. Saved result filters query local rows, combine criteria with AND, and retain the stored ranks. Topic names match exact direct memberships after normalizing case, Unicode spelling and underscores. Length and view bounds exclude rows with no saved value for that field. Older completed runs open with unavailable metadata. [MediaWiki categories API](https://www.mediawiki.org/wiki/API:Categories)

Completed runs stream CSV, JSON and wikitext from the same filtered query as the results page. The exports keep saved rank, assessment labels, length, view coverage and the score breakdown. JSON also includes the run's project, target language, date window and weights. CSV treats formula-like text as a literal, and the wikitext table escapes title and assessment text before linking to English Wikipedia. [CSV output in Django](https://docs.djangoproject.com/en/6.1/howto/outputting-csv/) · [MediaWiki tables](https://www.mediawiki.org/wiki/Help:Tables)

A work list references a completed run. Creating it stores work items for the selected ranked gaps together in one transaction. The selected gaps are the saved results matching the organiser's current filters. A UUID provides a share URL that anyone with the link can open. The creator owns the list as organiser. Signed-in visitors can join as editors, with one membership per account and list. These roles are scoped to each list. The personal index shows lists the account owns or has joined. These pages use saved data without calling Wikimedia.

A work item is available when it has no claimant. Organisers and editors can claim available items. The claimant can release the item and edit its shared note. Notes remain with the item after release. Each change checks the expected revision and the current claimant in one database update. Two requests attempting to claim the same item at the same revision can update at most one row between them. A stale release or note edit gets a conflict response, even if the same editor released and reclaimed the item.

The publication worker groups pending work items by target language and checks up to 50 distinct English page IDs at a time. It uses the saved ID to follow page moves and skips deleted pages, redirects and disambiguation pages. A matching interlanguage link records its target title and the first time the worker observed the link. This closes the item and preserves its claimant and note. The observation records when the link was detected. Authorship and the date of the first edit are separate from detection. Each batch is validated before its updates are committed, and later runs skip published items. [MediaWiki language links API](https://www.mediawiki.org/wiki/API:Langlinks)

Successful claims write a timestamped event in the same transaction as the item update. The progress collector scans
the linked target article from list creation through publication detection. It matches public revision authors to the
organiser and joined editors through their Wikimedia central IDs. For each matching revision, the collector saves
the positive difference in approximate rendered word counts between that revision and its parent. It can retry
unfinished items without duplicating contributions. Raw article text stays out of the database. [MediaWiki revisions API](https://www.mediawiki.org/wiki/API:Revisions) [CentralAuth API](https://www.mediawiki.org/wiki/Extension:CentralAuth/API)

The shared progress page combines current item totals with recorded claim events, publication detections and word
estimates. Weekly reports use Monday boundaries in UTC. Publications credit the claimant at detection. Word
estimates credit the public revision author. Claims made before event tracking still appear in the current totals.

Work lists stream a micro-task CSV from unpublished items in saved rank order. Each item produces a lead
paragraph task and an infobox task. Rows include the target language, source and work item links, and whether
the item is available or claimed. The export reads saved data and reuses the results CSV's cell escaping.

Publishing a ranking also saves an immutable gap count in the same transaction. Its scope uses the same
project identifier as WP1 and the normalized target language. The history page compares the latest saved
counts by run request date in UTC without listing other run IDs. A change in the total may reflect new
language links, changes to the project assessments, or both.

## Wikimedia sign-in

ArticleGap uses the confidential OAuth 2.0 authorization code flow on Meta-Wiki with PKCE and the identity-only `mwoauth-authonly` scope. The callback consumes the browser session's short-lived state before exchanging the code. The access token is used once to read the profile and is discarded along with any refresh token. Django stores the authenticated session, the Wikimedia central ID and the current public username. The central ID preserves the local account across Wikimedia username changes. [Wikimedia OAuth developer guide](https://www.mediawiki.org/wiki/OAuth/For_Developers) · [Wikimedia app guidelines](https://meta.wikimedia.org/wiki/OAuth_app_guidelines)

## Toolforge

The WSGI process and workers share a production MariaDB database. The web process serves the bundled assets via WhiteNoise and exposes `/healthz/` for database readiness. The continuous gap worker and scheduled publication check use the existing management commands. See the [production and Toolforge guide](toolforge.md) for the runtime and database requirements.
