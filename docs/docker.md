# Run ArticleGap with Docker Compose

Install Docker with the Compose plugin. From the repository root, create a local `.env` using Python 3.
Keep that file with the Compose database volume. MariaDB uses its password when it creates the database.

```sh
python -c "from secrets import token_hex; from pathlib import Path; Path('.env').open('x').writelines([f'ARTICLEGAP_SECRET_KEY={token_hex(48)}\n', f'ARTICLEGAP_DB_PASSWORD={token_hex(32)}\n'])"
docker compose up --build --wait
```

Open http://127.0.0.1:8000/. Set `ARTICLEGAP_LOCAL_PORT` in `.env` to use a different host port.
The web service migrates MariaDB and prepares compressed static assets before it accepts requests. A separate worker
starts after the database-backed health probe succeeds and picks up queued runs. Verify both services with
`docker compose ps` and look at run processing with `docker compose logs -f worker`.
Run `python scripts/smoke_docker.py --port 8000` to check the database connection, home page,
compressed stylesheet, sitemap, and API response.

To use Wikimedia sign-in, set the three OAuth variables from the [README](../README.md#wikimedia-sign-in)
using a consumer registered for the callback address you use. To check for publications and collect progress,
start Compose with `docker compose --profile publications up --wait`.

`docker compose down` stops this stack. The named database volume keeps the saved runs and work lists between starts.
This Compose setup is intended for loopback HTTP. See the [production runbook](toolforge.md) for HTTPS hosting.

## Isolated browser and concurrency checks

Use a separate Compose project name and a spare port, such as `8768`. The test overlay uses an in-memory
MariaDB data directory and mounts a local identity provider with two fixture accounts. Start its `web` service
with the command below. Install the frontend dependencies and Chromium as in [local development](../README.md#local-development).

```sh
ARTICLEGAP_LOCAL_PORT=8768 docker compose -p articlegap-qa -f compose.yaml -f compose.test.yaml up --build --wait web
docker compose -p articlegap-qa -f compose.yaml -f compose.test.yaml exec web python frontend/browser/verify_worker.py
cd frontend
ARTICLEGAP_BROWSER_ORIGIN=http://127.0.0.1:8768 ARTICLEGAP_TEST_CONCURRENCY=1 npm run test:browser -- concurrency.spec.js
```

Recreate the fixture stack before running the rest of Playwright, since the concurrency check fills the run quotas.
Run the same command without `ARTICLEGAP_TEST_CONCURRENCY` or the filename to test both interface languages.
