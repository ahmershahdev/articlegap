# ArticleGap roadmap

GitHub milestones use the same names and dates. A milestone is done when every item is ticked, CI is green on `main`
and the README describes what now works.

## M1 MVP: one WikiProject in, ranked gaps out

Target: 2027-01-31. A command and one page that list the missing articles of a WikiProject in a target language, ranked by importance.

- [x] Django project, settings per environment, CI with tests, Ruff and type checks
- [x] Action API client with batching, continuation, retries and a proper User-Agent
- [x] Fetch a WikiProject's articles with importance and quality; compare WP1's API with assessment categories and record the choice in `docs/decisions.md`
- [x] Find articles without an interlanguage link to the target language; handle redirects and disambiguation pages
- [x] First ranking by importance, then quality
- [x] `find_gaps <project> --lang ur` command and a server-rendered results page
- [x] Recorded fixtures for one small and one large WikiProject

## M2 Ranking, filters and saved runs

Target: 2027-02-14. Rankings a person can trust and reopen without new API calls.

- [x] Pageviews client with caching and a date window
- [x] Score = importance + quality + pageviews, with adjustable weights and the parts shown per article
- [x] Background runs with progress, cancel, retry and resume
- [x] Filters: importance, quality class, minimum views, article length, topic category
- [x] CSV and JSON export, and a wikitext table to paste on a wiki page
- [x] Measure one large WikiProject end to end and record the time and number of API calls in [the benchmark report](performance.md)

## M3 Work lists for editing groups

Target: 2027-03-14. An organiser turns a run into a list and a group works through it.

- [x] Sign in with Wikimedia OAuth, least scope needed
- [x] Create a work list from a run; share link; roles for organiser and editor
- [x] Claim, release and note an item; two people cannot claim the same item
- [x] Detect publication from the interlanguage link and mark the item done
- [x] Progress page: claimed, published, words added, per editor and per week
- [x] Micro-task export: small tasks such as a lead paragraph or an infobox

## M4 Interface, Urdu and hosting preparation

Target: 2027-04-18. English and Urdu interfaces, with production setup documented in the GitHub repository.

- [x] Vue and Codex front end for results and work lists
- [x] English and Urdu interface, right-to-left layout, Urdu strings checked by the owner
- [x] Accessibility pass with keyboard and screen reader, automated checks in CI
- [x] Prepare Toolforge hosting: production database, job commands, OAuth setup and health endpoint
- [x] Rate limits and an abuse check on run creation
- [x] Playwright tests for the main journeys in both languages

## M5 Evidence, docs and v1.0.0

Target: 2027-05-16. Proof the ranking helps, and a release.

- [x] Compare rankings with a hand-picked list for two WikiProjects and publish the result, good or bad
- [x] Gap snapshots over time: is the gap closing?
- [x] Public read-only API with [documentation](api.md)
- [x] [Organiser guide](organiser-guide.md), [contributor guide](../CONTRIBUTING.md), and [security policy](../SECURITY.md)
- [x] Screenshots, captioned walkthrough, [portfolio page](https://ahmershah.dev/projects/articlegap), and [v1.0.0 release](https://github.com/ahmershahdev/articlegap/releases/tag/v1.0.0)
