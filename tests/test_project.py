from runpy import run_module
from urllib.parse import parse_qs, urlsplit

import pytest
from django.apps import apps
from django.conf import settings
from django.core.checks import run_checks
from django.core.exceptions import ImproperlyConfigured


def test_django_project_passes_system_checks() -> None:
    assert apps.is_installed("gaps")
    assert run_checks() == []


def test_test_settings_use_an_in_memory_database() -> None:
    name = str(settings.DATABASES["default"]["NAME"])
    uri = urlsplit(name)
    assert name == ":memory:" or (
        uri.scheme == "file" and parse_qs(uri.query).get("mode") == ["memory"]
    )


@pytest.mark.parametrize(
    ("secret_key", "allowed_hosts", "missing_setting"),
    [
        ("", "example.org", "ARTICLEGAP_SECRET_KEY"),
        ("example-key", " , ", "ARTICLEGAP_ALLOWED_HOSTS"),
        ("example-key", "example.org,*", "ARTICLEGAP_ALLOWED_HOSTS"),
    ],
)
def test_production_requires_explicit_configuration(
    monkeypatch: pytest.MonkeyPatch,
    secret_key: str,
    allowed_hosts: str,
    missing_setting: str,
) -> None:
    monkeypatch.setenv("ARTICLEGAP_SECRET_KEY", secret_key)
    monkeypatch.setenv("ARTICLEGAP_ALLOWED_HOSTS", allowed_hosts)

    with pytest.raises(ImproperlyConfigured, match=missing_setting):
        run_module("config.settings.production")


def test_production_reads_allowed_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARTICLEGAP_SECRET_KEY", "example-key")
    monkeypatch.setenv("ARTICLEGAP_ALLOWED_HOSTS", " example.org, www.example.org, ")

    production = run_module("config.settings.production")

    assert production["SECRET_KEY"] == "example-key"
    assert production["ALLOWED_HOSTS"] == ["example.org", "www.example.org"]
