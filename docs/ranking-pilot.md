# Ranking pilot for Urdu Wikipedia

Pageviews improved the top three in the Pakistan sample from one to two shortlist matches. In Semantic Web,
adding Pageviews made no difference, and alphabetical order found more of the shortlisted topics than either
scored ranking. This exploratory check measures agreement with one editorial shortlist per project.

## How the comparison was made

1. Replay the recorded [WP1 assessments and MediaWiki language links](../tests/fixtures/README.md). Semantic Web
   covers the full project capture of 18 assessed entries. Pakistan covers the first 60 assessable titles in
   the recorded WP1 ordering. The unfiltered Urdu gap pools contain 7 and 12 articles, respectively.
2. Review the gap titles in alphabetical order. Fix a three-topic shortlist for each project based on relevance,
   usefulness to a general Urdu reader, and breadth of coverage. [Shortlists and reasons](evidence/shortlists.json)
3. Retrieve English Wikipedia user Pageviews across all access methods from 2026-11-10 through 2026-12-09 UTC.
   All 19 lookups had data for the full 30 days. The comparison replays those values. [Captured inputs](evidence/pilot.json) · [Wikimedia Pageviews reference](https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/reference/page-views.html)
4. Count how many shortlist titles appear in the first three positions under the default 50/30/20 weights,
   the same assessment weights with Pageviews set to zero, and alphabetical ordering.

The shortlists were fixed before retrieving the Pageviews and computing these comparisons. The existing fixture
tests already published the assessment-only leaders, so the review was exploratory. There was no independent
reviewer or editing-outcome study.

| Pool | Ordering | Matches | First three |
| --- | --- | --- | --- |
| Semantic Web | Default weights | 1/3 | Semantic HTML, SAWSDL, People Cards |
| Semantic Web | Assessments only | 1/3 | Semantic HTML, SAWSDL, People Cards |
| Semantic Web | Alphabetical | 2/3 | Argument Web, GoodRelations, Knowledge Graph (Google) |
| Pakistan sample | Default weights | 2/3 | Inland Customs Line, Operation Python, South Asian river dolphin |
| Pakistan sample | Assessments only | 1/3 | Inland Customs Line, Operation Python, Mortimer Wheeler |
| Pakistan sample | Alphabetical | 0/3 | 3rd Bengal Light Cavalry, Ambulocetus, Boukephala and Nikaia |

Pageviews moved South Asian river dolphin into the Pakistan top three, while Cotton production in Pakistan
still missed it. Semantic Web kept Semantic HTML first, while the shortlist preferred GoodRelations and the
Google Knowledge Graph over the other two scored leaders. The Pakistan sample is small and ordered by the
source. These results do not estimate quality across the full Pakistan project or predict publishing activity.

From the repository root, replay the comparison using the stored inputs without network requests:

```sh
uv run --locked python -m gaps.evidence
```
