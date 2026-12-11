from typing import Any
from uuid import UUID

from django import forms
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .filters import ResultFilters
from .models import GapItem, GapRun, RunPhase, RunStatus
from .ranking import DEFAULT_WEIGHTS, ScoreWeights
from .runs import (
    TRANSITIONS,
    change_run_status,
    enqueue_run,
    saved_items,
    saved_results,
)


class GapSearchForm(forms.Form):
    project = forms.CharField(
        label="WikiProject",
        max_length=255,
        widget=forms.TextInput(attrs={"placeholder": "Pakistan"}),
    )
    language = forms.CharField(
        label="Target language",
        max_length=32,
        initial="ur",
        widget=forms.TextInput(attrs={"spellcheck": "false"}),
    )
    importance_weight = forms.IntegerField(
        label="Importance",
        min_value=0,
        max_value=100,
        required=False,
        initial=DEFAULT_WEIGHTS.importance,
    )
    quality_weight = forms.IntegerField(
        label="Quality",
        min_value=0,
        max_value=100,
        required=False,
        initial=DEFAULT_WEIGHTS.quality,
    )
    pageviews_weight = forms.IntegerField(
        label="Pageviews",
        min_value=0,
        max_value=100,
        required=False,
        initial=DEFAULT_WEIGHTS.pageviews,
    )

    def clean(self) -> dict[str, Any]:
        cleaned = self.cleaned_data
        if self.errors:
            return cleaned
        supplied = {
            name: value
            for name in ("importance", "quality", "pageviews")
            if (value := cleaned[f"{name}_weight"]) is not None
        }
        try:
            cleaned["weights"] = ScoreWeights(**supplied)
        except ValueError as error:
            raise forms.ValidationError(str(error)) from error
        return cleaned


@require_http_methods(["GET", "POST"])
def gap_search(request: HttpRequest) -> HttpResponse:
    form = GapSearchForm()
    status = 200
    if request.method == "POST":
        form = GapSearchForm(request.POST)
        status = 400
        if form.is_valid():
            run = enqueue_run(
                form.cleaned_data["project"],
                form.cleaned_data["language"],
                form.cleaned_data["weights"],
            )
            return redirect("gap-run", run_id=run.pk)

    return render(
        request, "gaps/search.html", {"form": form, "results": None}, status=status
    )


@require_http_methods(["GET", "POST"])
def gap_run(request: HttpRequest, run_id: UUID) -> HttpResponse:
    run = get_object_or_404(GapRun, pk=run_id)
    status = 200
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action not in TRANSITIONS:
            return HttpResponseBadRequest("Choose a supported run action.")
        if change_run_status(run.pk, action):
            return redirect("gap-run", run_id=run.pk)
        run.refresh_from_db()
        status = 409
    results = None
    filters = None
    if run.status == RunStatus.COMPLETED:
        items = saved_items(run)
        filters = ResultFilters(items, request.GET or None)
        if not filters.is_bound:
            results = list(saved_results(run, items=items))
        elif filters.is_valid():
            results = list(saved_results(run, items=filters.apply(items)))
        else:
            status = 400
    metadata_checked = None
    if run.phase == RunPhase.METADATA:
        metadata_checked = GapItem.objects.filter(
            run=run, metadata_checked=True
        ).count()
    return render(
        request,
        "gaps/search.html",
        {
            "run": run,
            "results": results,
            "filters": filters,
            "metadata_checked": metadata_checked,
            "action_conflict": status == 409,
        },
        status=status,
    )
