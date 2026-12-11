from uuid import UUID

from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_safe

from .models import GapRun, RunStatus, Snapshot


@require_safe
def gap_history(request: HttpRequest, run_id: UUID) -> HttpResponse:
    run = get_object_or_404(GapRun, pk=run_id, status=RunStatus.COMPLETED)
    snapshots = list(
        Snapshot.objects.filter(scope=Snapshot.scope_for(run.project, run.language))
        .order_by("-requested_at", "-run_id")
        .values("requested_at", "gap_count")[:20]
    )
    delta = (
        snapshots[0]["gap_count"] - snapshots[1]["gap_count"]
        if len(snapshots) > 1
        else None
    )
    return render(
        request,
        "gaps/gap_history.html",
        {"run": run, "snapshots": snapshots, "delta": delta},
    )
