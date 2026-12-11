from typing import Any

from django import forms
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from .ranking import DEFAULT_WEIGHTS, RankedGap, ScoreWeights
from .services import ranked_gaps_for
from .sources.mediawiki import MediaWikiError
from .sources.pageviews import PageviewsError
from .sources.wikipedia import UnsupportedLanguage
from .sources.wp1 import ProjectNotFound, WP1Error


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
    results: list[RankedGap] | None = None
    status = 200
    if request.method == "POST":
        form = GapSearchForm(request.POST)
        status = 400
        if form.is_valid():
            try:
                results = ranked_gaps_for(
                    form.cleaned_data["project"],
                    form.cleaned_data["language"],
                    weights=form.cleaned_data["weights"],
                )
                status = 200
            except UnsupportedLanguage as error:
                form.add_error("language", str(error))
            except (ValueError, ProjectNotFound) as error:
                form.add_error("project", str(error))
            except WP1Error, MediaWikiError, PageviewsError:
                form.add_error(
                    None,
                    "Could not load assessments, language links or pageviews. Try again.",
                )
                status = 502

    return render(
        request, "gaps/search.html", {"form": form, "results": results}, status=status
    )
