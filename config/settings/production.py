from os import environ

from django.conf.global_settings import STORAGES as DEFAULT_STORAGES
from django.core.exceptions import ImproperlyConfigured

from .base import *
from .base import MIDDLEWARE

SECRET_KEY = environ.get("ARTICLEGAP_SECRET_KEY", "")
if not SECRET_KEY:
    raise ImproperlyConfigured("Set ARTICLEGAP_SECRET_KEY for production.")

ALLOWED_HOSTS = [
    host.strip()
    for host in environ.get("ARTICLEGAP_ALLOWED_HOSTS", "").split(",")
    if host.strip()
]
if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("Set ARTICLEGAP_ALLOWED_HOSTS to the allowed hostnames.")

DB_NAME = environ.get("ARTICLEGAP_DATABASE_NAME", "")
DB_USER = environ.get("TOOL_TOOLSDB_USER", "")
DB_PASSWORD = environ.get("TOOL_TOOLSDB_PASSWORD", "")
if not all((DB_NAME, DB_USER, DB_PASSWORD)):
    raise ImproperlyConfigured(
        "Set ARTICLEGAP_DATABASE_NAME, TOOL_TOOLSDB_USER and TOOL_TOOLSDB_PASSWORD."
    )

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": DB_NAME,
        "USER": DB_USER,
        "PASSWORD": DB_PASSWORD,
        "HOST": environ.get("ARTICLEGAP_DATABASE_HOST", "tools.db.svc.wikimedia.cloud"),
        "PORT": environ.get("ARTICLEGAP_DATABASE_PORT", "3306"),
        "OPTIONS": {"charset": "utf8mb4", "connect_timeout": 5},
    }
}

MIDDLEWARE = [
    MIDDLEWARE[0],
    "whitenoise.middleware.WhiteNoiseMiddleware",
    *MIDDLEWARE[1:],
]
STORAGES = {
    **DEFAULT_STORAGES,
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_SECURE = True
LANGUAGE_COOKIE_SECURE = True

if environ.get("ARTICLEGAP_TRUST_PROXY_HTTPS") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
