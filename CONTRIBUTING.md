# Contributing to ArticleGap

Choose an item from the [roadmap](docs/roadmap.md) and check the [architecture](docs/architecture.md)
before changing a component. Keep each pull request to one item and each commit to one logical change.

1. Update your local `main` and create a branch.
2. Set up the [development environment](README.md#local-development). Commit the matching lockfile with
   any dependency change.
3. Add tests alongside behaviour changes. Use the recorded responses or small fixtures for all tests.
   Keep live API calls for separately documented benchmarks or manual checks.
4. Run Ruff, mypy, Django checks, pytest and the relevant frontend tests before pushing. If you changed
   migrations, run `uv run --locked python manage.py makemigrations --check --dry-run`.
   For Urdu changes, compile and commit the message catalogue.
5. Open a pull request that explains what changed, how it was verified, and any remaining limitations.
   Tick the roadmap item when it is complete. Resolve review threads and squash-merge after CI passes.

Use imperative commit titles and comments for intent or constraints that the code does not communicate.
Keep local settings, real OAuth credentials, and private data outside commits. Follow the
[code of conduct](CODE_OF_CONDUCT.md) and [security reporting process](SECURITY.md).
