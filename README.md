<p align="center">
  <img src="gaps/static/site/logo.png" width="96" height="96" alt="ArticleGap logo: two open pages with a space between them" />
</p>

<h1 align="center">ArticleGap</h1>

<p align="center">
  Find missing Wikipedia articles for a target language and turn ranked candidates into a shared editing work list.
</p>

<p align="center">
  <a href="https://ahmershah.dev/projects/articlegap">Project gallery</a> ·
  <a href="https://ahmershah.dev/projects/articlegap/walkthrough-720.mp4">Captioned walkthrough</a> ·
  <a href="https://github.com/ahmershahdev/articlegap/wiki">GitHub wiki</a> ·
  <a href="https://github.com/ahmershahdev/articlegap/releases/tag/v1.0.0">v1.0.0 release</a>
</p>

## Screenshots

![Rank and score breakdown for seven recorded Semantic Web candidates targeting Urdu](docs/screenshots/results.webp)

*Saved results for the Semantic Web WikiProject, targeting Urdu Wikipedia.*

| Shared work list | Urdu results |
| --- | --- |
| ![The organiser's Urdu editing workshop work list with claim status](docs/screenshots/workshop.webp) | ![The saved Semantic Web results in right-to-left Urdu](docs/screenshots/urdu.webp) |

The screenshots and walkthrough use recorded ranking data and local fixture accounts for editing actions.

## How it works

1. **Find candidates.** Choose an English WikiProject and a target Wikipedia edition. ArticleGap resolves redirects,
   skips disambiguation pages, and keeps assessed lists eligible. A candidate has no recorded link to the target
   edition. Check the target wiki for an existing article before starting work.
2. **Review the ranking.** Each saved result shows its importance, quality, and pageview contributions. Filter by
   assessment, views, English article length, or topic. Export matching results as CSV, JSON, or wikitext,
   or read completed runs through the [read-only v1 API](docs/api.md).
3. **Share the work.** Sign in with Wikimedia to create or join a work list. Editors can claim articles, add shared
   notes, and download lead paragraph and infobox micro-tasks. The publication worker detects new language links,
   and the progress page shows claims, publications, and estimated words added. [Organiser guide](docs/organiser-guide.md)

Web runs execute in a separate worker and can be reopened, canceled, retried, or resumed. **Gap history** compares
the 20 most recent completed counts for a WikiProject and target language. The English and right-to-left Urdu
interfaces work independently of the target edition.

## Evaluation

The [Urdu ranking pilot](docs/ranking-pilot.md) compares the default ranking with two baselines using recorded
Semantic Web and Pakistan candidates. The [large-project benchmark](docs/performance.md) documents runtime, API
request counts, and reproduction steps. The [roadmap](docs/roadmap.md) records the completed milestones.

## Stack

| Layer | Technology |
| --- | --- |
| Application and job runner | Python 3.14, Django, Django management commands |
| Wikimedia data | WikiProject assessments via WP1, MediaWiki Action API, Wikimedia Pageviews API |
| Interface | Django templates, Vue, Wikimedia Codex, gettext |
| Persistence | SQLite locally, MariaDB with production settings |
| Verification | pytest, Playwright, axe, Ruff, mypy, GitHub Actions |
| Hosting configuration | Gunicorn, WhiteNoise and a Toolforge runbook |

The saved results and work list tables use Vue and Wikimedia Codex when frontend assets are built. Results
support sorting and client-side pagination. Django renders the initial tables and provides the search, filters,
work list actions, and exports.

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

For a SQLite development setup, install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run these
commands from the repository root.

```sh
uv sync --locked
uv run --locked python manage.py migrate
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

Run `uv run --locked python manage.py find_gaps Semantic_Web --lang ur` to search from the command line.
The CLI runs in the foreground by default. Pass `--background` to queue a run and print its status path.
`process_gap_runs --once` processes at most one queued or interrupted run.

Run `uv run --locked python manage.py check_publications` to check pending work items once. Use
`check_publications --watch` in a separate worker to check immediately and repeat each hour. The checks use saved
page IDs. Opening a work list displays the stored publication status.

Add `--with-progress` to the publication worker command to collect word estimates after each check. To collect
estimates separately, run `uv run --locked python manage.py collect_work_progress`.

Weights default to 50 for importance, 30 for quality, and 20 for pageviews. Adjust them in the web form or with
`--importance-weight`, `--quality-weight`, and `--pageviews-weight`. A pageview weight of zero skips those lookups.

### Verification

```sh
uv run --locked python manage.py check
uv run --locked python manage.py makemigrations --check --dry-run
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest
```

`manage.py` defaults to development settings. Pytest loads the test settings and blocks network sockets. The WSGI
entry point defaults to production settings. See the [production and Toolforge guide](docs/toolforge.md) for the
database requirements, worker commands, and health endpoint.

After changing the Urdu catalogue, rebuild it with `uvx --from babel==2.19.0 pybabel compile -d locale -D django`.

### Wikimedia sign-in

Set `ARTICLEGAP_WIKIMEDIA_CLIENT_ID`, `ARTICLEGAP_WIKIMEDIA_CLIENT_SECRET`, and `ARTICLEGAP_WIKIMEDIA_REDIRECT_URI`
in the server environment to enable sign-in. Use a confidential Wikimedia OAuth 2.0 authorization code consumer
with the identity-only `mwoauth-authonly` grant. Register the exact HTTPS callback URL ending in
`/auth/wikimedia/callback/`. Local Django debug mode also accepts a loopback HTTP callback. The app stores the
public username and central account ID for sign-in.
[Wikimedia app guidelines](https://meta.wikimedia.org/wiki/OAuth_app_guidelines)

## Guides

- [Organiser guide](docs/organiser-guide.md) and [GitHub wiki](https://github.com/ahmershahdev/articlegap/wiki)
- [Architecture](docs/architecture.md), [API reference](docs/api.md), and [Toolforge runbook](docs/toolforge.md)
- [Contributing](CONTRIBUTING.md), [code of conduct](CODE_OF_CONDUCT.md), and [security reporting](SECURITY.md)
- [Documentation index for assistants](llms.txt) and [plain-text handbook](llms-full.txt)
- [Release packages, captions and checksums](https://github.com/ahmershahdev/articlegap/releases)
- [Engineering case study](https://ahmershah.dev/blogs/articlegap-case-study) and [article on missing language links](https://ahmershah.dev/blogs/a-missing-wikipedia-language-link)

## Out of scope

Machine translation, writing article text, editing Wikipedia on a user's behalf.

## License

[MIT](LICENSE). Maintained by [Syed Ahmer Shah](https://ahmershah.dev).
