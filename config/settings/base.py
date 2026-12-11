from os import environ
from pathlib import Path

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "accounts",
    "gaps",
]
AUTH_USER_MODEL = "accounts.User"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "config.metadata.search_indexing",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.contrib.auth.context_processors.auth",
                "django.template.context_processors.request",
                "accounts.views.sign_in_context",
                "config.metadata.site_metadata",
            ],
        },
    },
]

LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("ur", "اردو")]
LOCALE_PATHS = [Path(__file__).resolve().parents[2] / "locale"]
TIME_ZONE = "UTC"

STATIC_URL = "static/"
STATIC_ROOT = Path(__file__).resolve().parents[2] / "staticfiles"

WIKIMEDIA_OAUTH_CLIENT_ID = environ.get("ARTICLEGAP_WIKIMEDIA_CLIENT_ID", "")
WIKIMEDIA_OAUTH_CLIENT_SECRET = environ.get("ARTICLEGAP_WIKIMEDIA_CLIENT_SECRET", "")
WIKIMEDIA_OAUTH_REDIRECT_URI = environ.get("ARTICLEGAP_WIKIMEDIA_REDIRECT_URI", "")
WIKIMEDIA_OAUTH_ALLOW_LOOPBACK_HTTP = False
