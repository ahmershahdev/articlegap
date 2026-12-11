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


@pytest.mark.parametrize("trust_proxy", [False, True])
def test_production_reads_host_and_database_settings(
    monkeypatch: pytest.MonkeyPatch, trust_proxy: bool
) -> None:
    monkeypatch.setenv("ARTICLEGAP_SECRET_KEY", "example-key")
    monkeypatch.setenv("ARTICLEGAP_ALLOWED_HOSTS", " example.org, www.example.org, ")
    monkeypatch.setenv("ARTICLEGAP_DATABASE_NAME", "fixture__articlegap")
    monkeypatch.setenv("TOOL_TOOLSDB_USER", "fixture")
    monkeypatch.setenv("TOOL_TOOLSDB_PASSWORD", "fixture-value")
    monkeypatch.delenv("ARTICLEGAP_DATABASE_HOST", raising=False)
    monkeypatch.setenv("ARTICLEGAP_TRUST_PROXY_HTTPS", str(int(trust_proxy)))

    production = run_module("config.settings.production")

    assert production["SECRET_KEY"] == "example-key"
    assert production["ALLOWED_HOSTS"] == ["example.org", "www.example.org"]
    assert production["DATABASES"]["default"]["ENGINE"] == "django.db.backends.mysql"
    assert production["DATABASES"]["default"]["NAME"] == "fixture__articlegap"
    assert production["DATABASES"]["default"]["HOST"] == "tools.db.svc.wikimedia.cloud"
    assert production["STORAGES"]["staticfiles"]["BACKEND"] == (
        "whitenoise.storage.CompressedManifestStaticFilesStorage"
    )
    assert production["LANGUAGE_COOKIE_SECURE"]
    assert production.get("SECURE_PROXY_SSL_HEADER") == (
        ("HTTP_X_FORWARDED_PROTO", "https") if trust_proxy else None
    )


def test_production_requires_database_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARTICLEGAP_SECRET_KEY", "example-key")
    monkeypatch.setenv("ARTICLEGAP_ALLOWED_HOSTS", "example.org")
    monkeypatch.delenv("ARTICLEGAP_DATABASE_NAME", raising=False)

    with pytest.raises(ImproperlyConfigured, match="ARTICLEGAP_DATABASE_NAME"):
        run_module("config.settings.production")
