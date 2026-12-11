from pathlib import Path

from .base import *

DEBUG = True
SECRET_KEY = "django-insecure-local-development"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": Path(__file__).resolve().parents[2] / "db.sqlite3",
    },
}
