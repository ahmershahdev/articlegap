# Recorded project fixtures

These read-only captures were made on 2026-12-11 against the public [WP1 project articles API](https://api.wp1.openzim.org/) and [English Wikipedia Action API](https://en.wikipedia.org/w/api.php). Each JSONL line records one request and its response. WP1 rows retain the title, talk-page title and two rating labels. The site-info response keeps the Urdu interwiki entry. Wikipedia title-query responses are kept as returned.

| Fixture | Coverage | Expected result |
| --- | --- | --- |
| `semantic-web-ur.jsonl` | Complete Semantic Web project, 18 WP1 rows | 7 Urdu gaps |
| `pakistan-ur.jsonl` | First 60 assessable titles from two 30-row WP1 pages and two MediaWiki title batches. WP1 reported 48,827 total rows. | 12 Urdu gaps in the sample |

The replay tests verify request order, pagination, title batching, and the final ranking with network sockets disabled. The Pakistan fixture is a bounded sample of a large project.
