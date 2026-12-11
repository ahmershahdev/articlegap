from ipaddress import IPv6Address, ip_address
from time import time

from django.db import transaction
from django.db.models import F
from django.http import HttpRequest
from django.utils.crypto import salted_hmac

from .models import GapRun, RunCreationQuota
from .ranking import ScoreWeights
from .runs import enqueue_run

WINDOW_SECONDS = 15 * 60
ANONYMOUS_LIMIT = 3
USER_LIMIT = 12


class RunCreationLimited(Exception):
    def __init__(self, retry_after: int) -> None:
        self.retry_after = retry_after


def enqueue_web_run(
    request: HttpRequest, project: str, language: str, weights: ScoreWeights
) -> GapRun:
    if request.user.is_authenticated:
        actor, limit = f"user:{request.user.pk}", USER_LIMIT
    else:
        try:
            address = ip_address(request.META.get("REMOTE_ADDR", ""))
            if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
                address = address.ipv4_mapped
            actor = f"ip:{address}"
        except ValueError:
            actor = "ip:unknown"
        limit = ANONYMOUS_LIMIT

    now = int(time())
    window_start = now - now % WINDOW_SECONDS
    actor_key = salted_hmac(
        "articlegap.run_quota", actor, algorithm="sha256"
    ).hexdigest()
    quota, _created = RunCreationQuota.objects.get_or_create(
        actor=actor_key, window_start=window_start
    )
    with transaction.atomic():
        if not RunCreationQuota.objects.filter(pk=quota.pk, used__lt=limit).update(
            used=F("used") + 1
        ):
            raise RunCreationLimited(window_start + WINDOW_SECONDS - now)
        return enqueue_run(project, language, weights)


def prune_run_creation_quotas() -> None:
    now = int(time())
    oldest_window = now - now % WINDOW_SECONDS - WINDOW_SECONDS
    RunCreationQuota.objects.filter(window_start__lt=oldest_window).delete()
