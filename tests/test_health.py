from unittest.mock import patch

import pytest
from django.db import OperationalError
from django.test import Client


@pytest.mark.django_db
def test_health_checks_the_database(client: Client) -> None:
    response = client.get("/healthz/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "no-store" in response.headers["Cache-Control"]
    assert client.head("/healthz/").status_code == 200


def test_health_does_not_expose_database_errors(client: Client) -> None:
    with patch(
        "config.health.connection.cursor", side_effect=OperationalError("details")
    ):
        response = client.get("/healthz/")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
    assert "no-store" in response.headers["Cache-Control"]
