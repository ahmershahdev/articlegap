from django import forms
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from .ranking import RankedGap
from .services import ranked_gaps_for
from .sources.mediawiki import MediaWikiError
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
                    form.cleaned_data["project"], form.cleaned_data["language"]
                )
                status = 200
            except UnsupportedLanguage as error:
                form.add_error("language", str(error))
            except (ValueError, ProjectNotFound) as error:
                form.add_error("project", str(error))
            except WP1Error, MediaWikiError:
                form.add_error(
                    None, "Could not load assessments or language links. Try again."
                )
                status = 502

    return render(
        request, "gaps/search.html", {"form": form, "results": results}, status=status
    )
