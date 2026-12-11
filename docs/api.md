# ArticleGap API v1

`GET /api/v1/runs/{run_id}/` returns a page of saved results for a completed run. `HEAD` returns the same
status and headers. Use the UUID at the end of a results URL or the `id` from a JSON export. A readable
slug followed by the UUID works too.

```sh
curl 'http://127.0.0.1:8000/api/v1/runs/RUN_UUID/?page_size=25&importance=High'
```

| Parameter | Accepted values |
|---|---|
| `page` | Positive integer, default 1 |
| `page_size` | 1–100, default 50 |
| `importance`, `quality` | An exact assessment label present in the run, such as `High` or `Stub` |
| `min_views` | Nonnegative view count. Rows without observations are excluded when this filter is set. |
| `min_length`, `max_length` | Nonnegative English article lengths in bytes |
| `category` | Exact category name. The `Category:` prefix is optional. |

The JSON envelope contains `run` (ID, project, target language, inclusive pageview window and weights),
`pagination` (`page`, `page_size`, `total_results`, `total_pages`) and `results` in stored rank order.
Results use the [JSON export's fields](../gaps/exports.py), with article IDs and URLs, assessments, length,
view totals and coverage, and score contributions. Missing measurements are `null`. Filtered results
preserve the original rank. An empty result set has one page.

Invalid values return 400 with `error: invalid_query` and field errors. An unknown or unfinished run returns
404 with `error: run_not_found`. A page after the last one returns 404 with `error: page_not_found`. Write
methods are rejected.

Requests read stored results without contacting Wikimedia or starting a job. There is no run directory.
Anyone who has the run ID can read its results. Treat links as shareable, and keep editor notes and
other personal information outside API requests. Successful responses allow private caching for five minutes.
