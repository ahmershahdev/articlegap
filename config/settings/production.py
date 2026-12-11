from os import environ

from django.core.exceptions import ImproperlyConfigured

from .base import *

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

CSRF_COOKIE_SECURE = True
SESSION_COOKIE_SECURE = True
