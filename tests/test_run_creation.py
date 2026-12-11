from unittest.mock import Mock

import pytest
from django.core.management import call_command
from django.test import Client

from accounts.models import User
from gaps.models import GapRun, RunCreationQuota
from gaps.run_creation import ANONYMOUS_LIMIT, USER_LIMIT, WINDOW_SECONDS

PAYLOAD = {"project": "Semantic Web", "language": "ur"}

pytestmark = pytest.mark.django_db


def test_anonymous_quota_is_per_address_and_expires(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 2 * WINDOW_SECONDS + 20
    monkeypatch.setattr("gaps.run_creation.time", lambda: now)
    address = "192.0.2.10"
    for _ in range(ANONYMOUS_LIMIT):
        assert client.post("/", PAYLOAD, REMOTE_ADDR=address).status_code == 302

    denied = client.post(
        "/",
        PAYLOAD,
        REMOTE_ADDR=f"::ffff:{address}",
        headers={"X-Forwarded-For": "192.0.2.99"},
    )
    assert denied.status_code == 429
    assert denied.headers["Retry-After"] == str(WINDOW_SECONDS - 20)
    assert denied.headers["Cache-Control"] == "no-store"
    assert b"Too many runs" in denied.content
    assert GapRun.objects.count() == ANONYMOUS_LIMIT
    actor = RunCreationQuota.objects.get().actor
    assert address not in actor
    assert len(actor) == 64

    assert client.post("/", PAYLOAD, REMOTE_ADDR="192.0.2.99").status_code == 302
    now += WINDOW_SECONDS
    assert client.post("/", PAYLOAD, REMOTE_ADDR=address).status_code == 302


def test_signed_in_quota_follows_the_account(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("gaps.run_creation.time", lambda: 2 * WINDOW_SECONDS)
    first = User.objects.create(username="first")
    second = User.objects.create(username="second")
    client.force_login(first)
    for _ in range(USER_LIMIT):
        assert client.post("/", PAYLOAD).status_code == 302

    assert client.post("/", PAYLOAD, REMOTE_ADDR="192.0.2.22").status_code == 429
    client.force_login(second)
    assert client.post("/", PAYLOAD).status_code == 302


def test_rate_limit_message_uses_the_ui_language(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("gaps.run_creation.time", lambda: WINDOW_SECONDS)
    monkeypatch.setattr("gaps.run_creation.ANONYMOUS_LIMIT", 1)
    client.cookies["django_language"] = "ur"
    assert client.post("/", PAYLOAD).status_code == 302

    response = client.post("/", PAYLOAD)

    assert response.status_code == 429
    assert "تلاش کی حد پوری ہو گئی ہے۔" in response.content.decode()


@pytest.mark.parametrize(
    "changes", [{"website": " "}, {"language": "../ur"}, {"language": "en"}]
)
def test_rejected_input_does_not_enqueue_or_consume_quota(
    client: Client, changes: dict[str, str]
) -> None:
    assert b'type="hidden" name="website"' in client.get("/").content
    assert client.post("/", PAYLOAD | changes).status_code == 400
    assert not GapRun.objects.exists()
    assert not RunCreationQuota.objects.exists()


def test_enqueue_failure_does_not_consume_quota(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "gaps.run_creation.enqueue_run", Mock(side_effect=RuntimeError("fixture error"))
    )
    with pytest.raises(RuntimeError, match="fixture error"):
        client.post("/", PAYLOAD)
    assert RunCreationQuota.objects.get().used == 0


def test_worker_prunes_older_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gaps.run_creation.time", lambda: 3 * WINDOW_SECONDS)
    for index in range(4):
        RunCreationQuota.objects.create(
            actor="fixture", window_start=index * WINDOW_SECONDS
        )

    call_command("process_gap_runs", "--once")

    assert set(RunCreationQuota.objects.values_list("window_start", flat=True)) == {
        2 * WINDOW_SECONDS,
        3 * WINDOW_SECONDS,
    }
