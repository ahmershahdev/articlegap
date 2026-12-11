# Large WikiProject benchmark

On 2026-12-11, a full run for WikiProject Cryptography checked for gaps on German Wikipedia (`de`). WP1 listed 1,978 project rows before ArticleGap's namespace and eligibility checks. The worker saved 923 ranked gaps and completed a Pageviews lookup for each. The run used the default weights of 50, 30 and 20 and the inclusive UTC Pageviews window from 2026-11-10 through 2026-12-09. It ran on a Windows development machine with Python 3.14.6, SQLite and a fresh in-process Pageviews cache. [WP1 project assessment counts](https://api.wp1.openzim.org/v1/projects/assessments)

| Step | Wall time | Outbound API requests |
| --- | ---: | ---: |
| Full discovery through saved ranking | 656.248 s (10 min 56 s) | 981 |
| Reopen saved results | 1.528 s | 0 |

| API | Requests |
| --- | ---: |
| WP1 project assessments | 4 |
| English Wikipedia Action API | 54 |
| Wikimedia Pageviews | 923 |
| **Total** | **981** |

Pageviews accounted for 94% of outbound requests. These are observations from one run. Runtime will vary with the project, reporting window, cache and network.

## Reproduce the run

Run the benchmark from a fresh process with the local Django settings and migrated SQLite database. Use the standard in-process Pageviews cache to start with an empty application cache.

```sh
uv run --locked python manage.py migrate
uv run --locked python manage.py measure_gap_run Cryptography --lang de
```

The command creates and claims its own run, then uses the same worker code as the background queue. It times discovery, metadata collection, Pageviews, ranking and saving. The request count includes retries and is grouped by API host. The benchmark waits at least 0.35 seconds between request starts and runs requests in series. [Wikimedia API rate limits](https://www.mediawiki.org/wiki/Wikimedia_APIs/Rate_limits)

The command then measures rendering the saved run view as a separate operation. The reopen time includes Django rendering and database reads. It excludes browser rendering and a network round trip to the local web server.
