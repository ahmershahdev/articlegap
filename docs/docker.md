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
Run `python scripts/smoke_docker.py http://127.0.0.1:8000` to check the database connection, home page,
compressed stylesheet, sitemap, and API response.

To use Wikimedia sign-in, set the three OAuth variables from the [README](../README.md#wikimedia-sign-in)
using a consumer registered for the callback address you use. To check for publications and collect progress,
start Compose with `docker compose --profile publications up --wait`.

`docker compose down` stops this stack. The named database volume keeps the saved runs and work lists between starts.
This Compose setup is intended for loopback HTTP. See the [production runbook](toolforge.md) for HTTPS hosting.
