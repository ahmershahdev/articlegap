# Production and Toolforge

ArticleGap is distributed through GitHub. This guide records the runtime setup for a future hosted instance.

## Database and settings

Use MariaDB 10.11 or later with Django 6.1. The current shared Toolforge ToolsDB runs MariaDB 10.6. Check the
upgrade before using the shared service and verify the server version before running migrations.
[Django database requirements](https://docs.djangoproject.com/en/6.1/releases/6.1/#dropped-support-for-mariadb-10-11) ·
[ToolsDB upgrade tracker](https://phabricator.wikimedia.org/T434679)

Once ToolsDB meets that requirement, create a database named `<credential-user>__articlegap` with the `utf8mb4`
character set. Build Service containers receive `TOOL_TOOLSDB_USER` and `TOOL_TOOLSDB_PASSWORD`. Set these
variables explicitly for a compatible MariaDB instance outside Toolforge.
[ToolsDB guide](https://wikitech.wikimedia.org/wiki/Help:Toolforge/ToolsDB) ·
[Toolforge environment variables](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Envvars)

Set `DJANGO_SETTINGS_MODULE=config.settings.production` for web and jobs, a random `ARTICLEGAP_SECRET_KEY`,
`ARTICLEGAP_ALLOWED_HOSTS` to the comma-separated web hostnames, and `ARTICLEGAP_DATABASE_NAME` to the database
name. `ARTICLEGAP_DATABASE_HOST` defaults to `tools.db.svc.wikimedia.cloud` and `ARTICLEGAP_DATABASE_PORT` to `3306`.
Use `ARTICLEGAP_TRUST_PROXY_HTTPS=1` only behind a trusted reverse proxy that strips any client-supplied
`X-Forwarded-Proto` and sets it for HTTPS requests.
[Django proxy settings](https://docs.djangoproject.com/en/6.1/ref/settings/#secure-proxy-ssl-header)

Anonymous run limits use the source address provided by the WSGI server. If the service runs behind a proxy,
configure the ingress and server to pass the verified client address as `REMOTE_ADDR`.

## Build and processes

Prepare a Linux runtime with Python 3.14 and the production extra from `uv.lock`. Building `mysqlclient` on
Linux requires a C compiler, `pkg-config`, and MySQL or MariaDB development headers. Build the frontend with
Node.js 22.12 or later. Use the same build for the web process and both jobs.

```sh
uv sync --locked --no-dev --extra production
npm --prefix frontend ci --ignore-scripts
npm --prefix frontend run build
```

With the production environment set, run `python manage.py migrate --noinput` once before starting a new
version. After building the frontend, run `python manage.py collectstatic --noinput` before starting the web
process. Django generates a new static URL whenever an asset changes. WhiteNoise caches these URLs and serves
gzip or Brotli when the browser supports it. Use the Python and Gunicorn installed in the build's virtual environment.
[WhiteNoise compression and caching](https://whitenoise.readthedocs.io/en/stable/django.html#add-compression-and-caching-support)

| Process | Schedule | Command |
| --- | --- | --- |
| Web | Continuous | `gunicorn --bind 0.0.0.0:8000 config.wsgi:application` |
| Gap runs | Continuous | `python manage.py process_gap_runs` |
| Publication and word counts | Hourly | `python manage.py check_publications --with-progress` |

For Toolforge, configure the web process and jobs to use the same compatible image and environment. Run the
publication command once per scheduled invocation so each job exits. Configure readiness probes against
`/healthz/`. It returns HTTP 200 when the app can query the database and 503 when the query fails.
[Toolforge Build Service](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Build_service) ·
[Toolforge Jobs](https://wikitech.wikimedia.org/wiki/Help:Toolforge/Jobs_framework)

## Wikimedia sign-in

Register a confidential OAuth 2.0 authorization code consumer on Meta-Wiki with the identity-only
`mwoauth-authonly` grant. Use the exact HTTPS callback URL ending in `/auth/wikimedia/callback/`.
Set `ARTICLEGAP_WIKIMEDIA_CLIENT_ID`, `ARTICLEGAP_WIKIMEDIA_CLIENT_SECRET`, and
`ARTICLEGAP_WIKIMEDIA_REDIRECT_URI` in the server environment. Keep credentials in the environment service.
[Wikimedia OAuth guide](https://www.mediawiki.org/wiki/OAuth/For_Developers) ·
[Meta-Wiki consumer registration](https://meta.wikimedia.org/wiki/Special:OAuthConsumerRegistration/propose)
