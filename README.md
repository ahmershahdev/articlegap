<img src="gaps/static/site/logo.png" width="96" height="96" alt="ArticleGap logo: two open pages with a space between them" />

# ArticleGap

Find possible Wikipedia article gaps from English WikiProject assessments. Pick a project and target
edition, review its ranked candidates, and turn the results into a work list an editing group can share.

[Project gallery](https://ahmershah.dev/projects/articlegap) ·
[Captioned walkthrough](https://ahmershah.dev/projects/articlegap/walkthrough-720.mp4) ·
[Case study](https://ahmershah.dev/blogs/articlegap-case-study) ·
[Article](https://ahmershah.dev/blogs/a-missing-wikipedia-language-link) ·
[GitHub wiki](https://github.com/ahmershahdev/articlegap/wiki)

## Screenshots

![Rank and score breakdown for seven recorded Semantic Web candidates targeting Urdu](docs/screenshots/results.webp)

| Shared work list | Urdu results |
|---|---|
| ![The organiser's Urdu editing workshop work list with claim status](docs/screenshots/workshop.webp) | ![The saved Semantic Web results in right-to-left Urdu](docs/screenshots/urdu.webp) |

The screenshots and walkthrough use the recorded pilot for rankings and local fixture accounts for editing actions.

## The problem

An organiser who runs an editing event needs a short list of articles worth writing. English Wikipedia already has
that knowledge: WikiProjects rate articles by importance and quality. Nothing carries those ratings over to the
languages where the articles do not exist. Wikimedia's GapFinder, which recommended missing articles, was deprecated
in July 2024.

## What makes it different

- Scope is a WikiProject, not a single seed article, so a group gets a list that matches its subject
- Ranking combines WikiProject importance, article quality and pageviews, and shows why an article ranks where it does
- Lists are shared and tracked: claimed, drafted, published, with publication detected from the wiki itself
- Accepts a target Wikipedia edition independently of the English or right-to-left Urdu interface

## Status

The [Urdu ranking pilot](docs/ranking-pilot.md) compares the default ranking with two baselines over
recorded Semantic Web and Pakistan gap pools. It includes the shortlist misses and the data to repeat the comparison.
Open **Gap history** on a completed run to compare the 20 most recent counts for the same WikiProject
and target language. Changes can reflect both new language links and changes to the assessed article pool.

The Django command and results page find articles missing from a target Wikipedia. M2 adds weighted scoring for
WikiProject importance, article quality, and pageviews, with each contribution visible in the results. Web runs
execute in a separate worker and can be reopened, canceled, retried, or resumed. The service
resolves redirects, skips disambiguation pages, and keeps assessed lists eligible.
Saved results can be filtered by importance, quality class, minimum views, English article length, and topic category.
Download the filtered rows as CSV or JSON, or open the wikitext table to copy into a wiki page.
Reuse completed runs through the [read-only v1 API](docs/api.md).
The [large-project benchmark](docs/performance.md) records runtime, API request counts, and how to reproduce the run.
M3 adds Wikimedia sign-in using an identity-only OAuth consumer. From a completed run, apply any filters and choose
**Create a work list** to save the matching articles in rank order. The creator is the organiser. Anyone with the
share link can view the list, and signed-in visitors can join as editors. **My work lists** shows lists you organise
or have joined. Organisers and editors can claim available items. The claimant can add a shared note or release the
item. Notes stay on the work list after release and are visible to anyone with its share link. The publication
worker marks an item published when English Wikipedia links to its target edition and saves the linked title and
detection date. The progress page shows current claims and publications alongside weekly and per-editor activity.
Words added are estimates from public revisions, and the page shows how many published items have been checked.
Use **Download micro-tasks (CSV)** on a work list to export lead paragraph and infobox tasks for unpublished
items. The CSV includes the source article, target language, work item link, and claim status.
See the [roadmap](docs/roadmap.md) and [architecture](docs/architecture.md).

| Milestone | Target | Result |
|---|---|---|
| M1 MVP: one WikiProject in, ranked gaps out | 2027-01-31 | A command and one page that list the missing articles of a WikiProject in a target language, ranked by importance. |
| M2 Ranking, filters and saved runs | 2027-02-14 | Rankings a person can trust and reopen without new API calls. |
| M3 Work lists for editing groups | 2027-03-14 | An organiser turns a run into a list and a group works through it. |
| M4 Interface, Urdu and hosting preparation | 2027-04-18 | English and Urdu interfaces, with production setup documented in the GitHub repository. |
| M5 Evidence, docs and v1.0.0 | 2027-05-16 | Proof the ranking helps, and a release. |

## Stack

| Layer | Technology |
|---|---|
| Application and job runner | Python 3.14, Django, Django management commands |
| Wikimedia data | WikiProject assessments via WP1, MediaWiki Action API, Wikimedia Pageviews API |
| Interface | Django templates, Vue, Wikimedia Codex, gettext |
| Persistence | SQLite locally, MariaDB with production settings |
| Verification | pytest, Playwright, axe, Ruff, mypy, GitHub Actions |
| Hosting configuration | Gunicorn, WhiteNoise and a Toolforge runbook |

The saved results and work list tables use Vue and Wikimedia Codex when frontend assets are built. Results
support sorting and client-side pagination. Django renders the initial tables and provides the search, filters,
work list actions, and exports.

Use the **English** and **اردو** buttons to switch the interface while keeping the current work list or
results page. Urdu uses right-to-left layout, independently of the target Wikipedia language.
After changing the Urdu catalogue, rebuild it with `uvx --from babel==2.19.0 pybabel compile -d locale -D django`.

## Data model

```mermaid
erDiagram
    GAP_RUN ||--o| SNAPSHOT : records
    GAP_RUN ||..o{ GAP_ITEM : ranks
    GAP_ITEM ||..o{ GAP_ITEM_CATEGORY : has
    GAP_RUN ||..o{ WORK_LIST : seeds
    USER ||..o{ WORK_LIST : organises
    USER }o..o{ WORK_LIST : joins
    WORK_LIST ||..o{ WORK_ITEM : contains
    GAP_ITEM ||..o{ WORK_ITEM : identifies
    USER |o..o{ WORK_ITEM : claims
    WORK_ITEM ||..o{ WORK_CLAIM : logs
    WORK_ITEM ||..o{ WORK_CONTRIBUTION : tracks
    USER |o..o{ WORK_CLAIM : made
    USER |o..o{ WORK_CONTRIBUTION : authored
    GAP_RUN {
        uuid id PK
        string project
        string language
        string status
    }
    GAP_ITEM {
        bigint id PK
        uuid run_id FK
        bigint page_id
        int rank
    }
    SNAPSHOT {
        uuid run_id PK, FK
        string scope
        datetime requested_at
        int gap_count
    }
    WORK_ITEM {
        bigint id PK
        uuid work_list_id FK
        bigint gap_id FK
        bigint claimed_by_id FK
        bigint revision
        datetime publication_detected_at
    }
```

Run creation counters live in a separate `RunCreationQuota` table, keyed by actor hash and time window.

## Local development

To run the web application and worker against MariaDB, use the [Docker Compose quick start](docs/docker.md).

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run these commands from the repository root.

```sh
uv sync --locked
uv run --locked python manage.py migrate
uv run --locked python manage.py find_gaps Semantic_Web --lang ur
uv run --locked python manage.py runserver
```

To build the frontend assets, use Node.js 22.12 or newer. Run `npm ci --ignore-scripts` and `npm run build` from
`frontend/`. Run `npm test` there for the frontend unit tests.
Install the Playwright Chromium browser with `npm exec --offline -- playwright install --only-shell chromium`, then run
`npm run test:browser` from `frontend/` to check accessibility and the run, results, and work-list journeys in
English and Urdu. The suite uses a temporary database and a local Wikimedia sign-in fixture.

For web runs, leave a worker running in a second terminal with `uv run --locked python manage.py process_gap_runs`.
Open `http://127.0.0.1:8000/` and submit a run to get its status URL. Use the project's exact WP1 name, with spaces
or underscores, and a target Wikipedia code such as `ur`. Save the status URL to reopen the results later.
The web form allows three new runs per client address or twelve per signed-in account in each 15-minute window.
You can still open saved runs while the form is rate-limited.
Topic filters use exact visible English Wikipedia category names. Length is measured in bytes. Start a new run to
collect length and category data for a project whose saved results predate the filters.

The CLI runs in the foreground by default. Pass `--background` to queue a run and print its status path.
`process_gap_runs --once` processes at most one queued or interrupted run.

Run `uv run --locked python manage.py check_publications` to check pending work items once. Use
`check_publications --watch` in a separate worker to check immediately and repeat each hour. The checks use saved
page IDs. Opening a work list displays the stored publication status.

Add `--with-progress` to the publication worker command to collect word estimates after each check. To collect
estimates separately, run `uv run --locked python manage.py collect_work_progress`.

Weights default to 50 for importance, 30 for quality, and 20 for pageviews. Adjust them in the web form or with
`--importance-weight`, `--quality-weight`, and `--pageviews-weight`. A pageview weight of zero skips those lookups.

To verify a change locally, run:

```sh
uv run --locked python manage.py check
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest
```

`manage.py` defaults to development settings. Pytest loads the test settings and blocks network sockets. The WSGI
entry point defaults to production settings. See the [production and Toolforge guide](docs/toolforge.md) for the
database requirements, worker commands, and health endpoint.

### Wikimedia sign-in

Set `ARTICLEGAP_WIKIMEDIA_CLIENT_ID`, `ARTICLEGAP_WIKIMEDIA_CLIENT_SECRET`, and `ARTICLEGAP_WIKIMEDIA_REDIRECT_URI`
in the server environment to enable sign-in. Use a confidential Wikimedia OAuth 2.0 authorization code consumer
with the identity-only `mwoauth-authonly` grant. Register the exact HTTPS callback URL ending in
`/auth/wikimedia/callback/`. Local Django debug mode also accepts a loopback HTTP callback. The app stores the
public username and central account ID for sign-in.
[Wikimedia app guidelines](https://meta.wikimedia.org/wiki/OAuth_app_guidelines)

## Guides

- [Organiser guide](docs/organiser-guide.md) for running an editing event
- [Architecture](docs/architecture.md), [API reference](docs/api.md), and [Toolforge runbook](docs/toolforge.md)
- [Contributing](CONTRIBUTING.md), [code of conduct](CODE_OF_CONDUCT.md), and [security reporting](SECURITY.md)
- [Documentation index for assistants](llms.txt) and [plain-text handbook](llms-full.txt)
- [Release packages, captions and checksums](https://github.com/ahmershahdev/articlegap/releases)

## Out of scope

Machine translation, writing article text, editing Wikipedia on a user's behalf.

## License

[MIT](LICENSE). Maintained by [Syed Ahmer Shah](https://ahmershah.dev).
