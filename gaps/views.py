from typing import Any
from uuid import UUID

from django import forms
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    StreamingHttpResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_http_methods, require_safe

from .exports import csv_rows, json_rows, wikitext_rows
from .filters import filter_items
from .models import GapItem, GapRun, RunPhase, RunStatus
from .ranking import DEFAULT_WEIGHTS, ScoreWeights
from .run_creation import RunCreationLimited, enqueue_web_run
from .runs import (
    TRANSITIONS,
    change_run_status,
    saved_items,
    saved_results,
)
from .sources.wikipedia import UnsupportedLanguage, normalize_target_language

EXPORT_LABELS = {
    "csv": _("Download CSV"),
    "json": _("Download JSON"),
    "wikitext": _("View wikitext"),
}


class GapSearchForm(forms.Form):
    website = forms.CharField(required=False, strip=False, widget=forms.HiddenInput)
    project = forms.CharField(
        label=_("WikiProject"),
        max_length=255,
        widget=forms.TextInput(attrs={"placeholder": "Pakistan"}),
    )
    language = forms.CharField(
        label=_("Target language"),
        max_length=32,
        initial="ur",
        widget=forms.TextInput(attrs={"spellcheck": "false"}),
    )
    importance_weight = forms.IntegerField(
        label=_("Importance"),
        min_value=0,
        max_value=100,
        required=False,
        initial=DEFAULT_WEIGHTS.importance,
    )
    quality_weight = forms.IntegerField(
        label=_("Quality"),
        min_value=0,
        max_value=100,
        required=False,
        initial=DEFAULT_WEIGHTS.quality,
    )
    pageviews_weight = forms.IntegerField(
        label=_("Pageviews"),
        min_value=0,
        max_value=100,
        required=False,
        initial=DEFAULT_WEIGHTS.pageviews,
    )

    def clean_language(self) -> str:
        try:
            return normalize_target_language(self.cleaned_data["language"])
        except UnsupportedLanguage as error:
            raise forms.ValidationError(
                _("Use a target Wikipedia language code such as 'ur'.")
            ) from error

    def clean(self) -> dict[str, Any]:
        cleaned = self.cleaned_data
        if cleaned.get("website"):
            raise forms.ValidationError(_("The run could not be queued."))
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
            raise forms.ValidationError(gettext(str(error))) from error
        return cleaned


@require_http_methods(["GET", "POST"])
def gap_search(request: HttpRequest) -> HttpResponse:
    form = GapSearchForm()
    status = 200
    retry_after = None
    if request.method == "POST":
        form = GapSearchForm(request.POST)
        status = 400
        if form.is_valid():
            try:
                run = enqueue_web_run(
                    request,
                    form.cleaned_data["project"],
                    form.cleaned_data["language"],
                    form.cleaned_data["weights"],
                )
            except RunCreationLimited as error:
                status = 429
                retry_after = error.retry_after
                form.add_error(
                    None, _("Too many runs. Wait a few minutes and try again.")
                )
            else:
                return redirect("gap-run", run_id=run.url_key)

    response = render(
        request, "gaps/search.html", {"form": form, "results": None}, status=status
    )
    if retry_after is not None:
        response["Retry-After"] = str(retry_after)
        response["Cache-Control"] = "no-store"
    return response


@require_http_methods(["GET", "POST"])
def gap_run(request: HttpRequest, run_id: UUID) -> HttpResponse:
    run = get_object_or_404(GapRun, pk=run_id)
    status = 200
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action not in TRANSITIONS:
            return HttpResponseBadRequest(_("Choose a supported run action."))
        if change_run_status(run.pk, action):
            return redirect("gap-run", run_id=run.url_key)
        run.refresh_from_db()
        status = 409
    results = None
    filters = None
    work_list_url = None
    export_links: list[tuple[str, str]] = []
    if run.status == RunStatus.COMPLETED:
        filters, items = filter_items(saved_items(run), request.GET)
        if items is None:
            status = 400
        else:
            results = list(saved_results(run, items=items))
            if results:
                work_list_url = reverse(
                    "work-list-create", args=[run.url_key], query=request.GET
                )
            export_links = [
                (
                    str(label),
                    reverse(
                        "gap-run-export", args=[run.url_key, kind], query=request.GET
                    ),
                )
                for kind, label in EXPORT_LABELS.items()
            ]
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
            "export_links": export_links,
            "work_list_url": work_list_url,
            "metadata_checked": metadata_checked,
            "action_conflict": status == 409,
        },
        status=status,
    )


@require_safe
def gap_run_export(
    request: HttpRequest, run_id: UUID, format_name: str
) -> HttpResponse | StreamingHttpResponse:
    if format_name not in EXPORT_LABELS:
        raise Http404("Unknown export format.")
    run = get_object_or_404(GapRun, pk=run_id)
    if run.status != RunStatus.COMPLETED:
        return HttpResponse(
            _("Exports are available when the run is complete."),
            status=409,
            content_type="text/plain",
        )
    form, items = filter_items(saved_items(run), request.GET)
    if items is None:
        return HttpResponseBadRequest(form.errors.as_text(), content_type="text/plain")

    rows = saved_results(run, items=items)
    if format_name == "csv":
        content, media_type, extension, disposition = (
            csv_rows(rows),
            "text/csv",
            "csv",
            "attachment",
        )
    elif format_name == "json":
        content, media_type, extension, disposition = (
            json_rows(run, rows),
            "application/json",
            "json",
            "attachment",
        )
    else:
        content, media_type, extension, disposition = (
            wikitext_rows(rows),
            "text/plain",
            "wiki",
            "inline",
        )

    return StreamingHttpResponse(
        content,
        content_type=f"{media_type}; charset=utf-8",
        headers={
            "Content-Disposition": f'{disposition}; filename="articlegap-{run.pk}.{extension}"'
        },
    )
