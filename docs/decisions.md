# Architecture decisions

## Use WP1 for English WikiProject assessments

The gap finder needs an English article title and its quality and importance ratings within a particular WikiProject. Both sources trace those ratings back to assessment categories placed on talk pages by WikiProject banners. [Wikipedia's assessment workflow](https://en.wikipedia.org/wiki/Wikipedia:Version_1.0_Editorial_Team/Work_via_WikiProjects)

| Source | Advantages | Trade-offs |
| --- | --- | --- |
| WP1 project articles API | Provides the title and both ratings together. Its documented `page` and `numRows` parameters support bounded JSON requests. | Coverage depends on the projects WP1 tracks, and bot updates can lag behind Wikipedia. It adds a service dependency. |
| MediaWiki assessment categories | Reads current category memberships directly through the Action API client. | Requires discovering each project's assessment category names, fetching memberships for the two scales, and joining them by talk-page title. Project-specific categories and scales add cases to maintain. |

Use [WP1](https://api.wp1.openzim.org/) for M1. Its combined records avoid reconstructing the project-specific join. Prefer bounded JSON pages of up to 500 records to keep memory use and retries scoped to one response. The API also offers a full-project TSV export, which can be reconsidered when measuring large runs. The client returns main-namespace assessments and preserves WP1's rating labels, including unknown importance and unassessed quality, for the ranking layer. [WP1 OpenAPI schema](https://github.com/openzim/wp1/blob/main/openapi.yml) · [MediaWiki category members API](https://www.mediawiki.org/wiki/API:Categorymembers)

Project identifiers use WP1's spelling and casing. For example, use `Pakistan` for WikiProject Pakistan. A project that WP1 does not track is reported separately from a project with no assessments. Paginated reads can overlap if WP1 updates between requests. The client yields each title once and retains its first observed assessment.
