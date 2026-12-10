# ArticleGap

Finds important Wikipedia articles that are missing in a language. Pick an English WikiProject and a target
language (Urdu first), get the missing articles ranked by importance, and turn them into a work list an editing group
can share and finish.

## The problem

An organiser who runs an editing event needs a short list of articles worth writing. English Wikipedia already has
that knowledge: WikiProjects rate articles by importance and quality. Nothing carries those ratings over to the
languages where the articles do not exist. Wikimedia's GapFinder, which recommended missing articles, was deprecated
in July 2024.

## What makes it different

- Scope is a WikiProject, not a single seed article, so a group gets a list that matches its subject
- Ranking combines WikiProject importance, article quality and pageviews, and shows why an article ranks where it does
- Lists are shared and tracked: claimed, drafted, published, with publication detected from the wiki itself
- Works for any language pair; the interface is in English and Urdu, with right-to-left layout

## Status

Planning. No code yet. The tasks for each milestone are in [docs/roadmap.md](docs/roadmap.md).

| Milestone | Target | Result |
|---|---|---|
| M1 MVP: one WikiProject in, ranked gaps out | 2027-01-31 | A command and one page that list the missing articles of a WikiProject in a target language, ranked by importance. |
| M2 Ranking, filters and saved runs | 2027-02-14 | Rankings a person can trust and reopen without new API calls. |
| M3 Work lists for editing groups | 2027-03-14 | An organiser turns a run into a list and a group works through it. |
| M4 Interface, Urdu and Toolforge launch | 2027-04-18 | A public tool people can use in Urdu. |
| M5 Evidence, docs and v1.0.0 | 2027-05-16 | Proof the ranking helps, and a release. |

## Stack

Python, Django, MediaWiki Action API, Pageviews API, Wikidata, Vue with Wikimedia's Codex components, pytest,
Playwright, GitHub Actions, Toolforge.

## Out of scope

Machine translation, writing article text, editing Wikipedia on a user's behalf.

## License

MIT.
