from uuid import UUID

from django import forms
from django.core.paginator import EmptyPage, Paginator
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_safe

from .exports import result_record, run_metadata
from .filters import ResultFilters
from .models import GapRun, RunStatus
from .runs import saved_items, saved_results


class ApiQuery(ResultFilters):
    page = forms.IntegerField(min_value=1, max_value=2**31 - 1, required=False)
    page_size = forms.IntegerField(min_value=1, max_value=100, required=False)


@require_safe
def run_results(request: HttpRequest, run_id: UUID) -> HttpResponse:
    run = GapRun.objects.filter(pk=run_id, status=RunStatus.COMPLETED).first()
    if run is None:
        return JsonResponse({"error": "run_not_found"}, status=404)

    items = saved_items(run)
    query = ApiQuery(items, request.GET)
    if not query.is_valid():
        return JsonResponse(
            {"error": "invalid_query", "fields": query.errors.get_json_data()},
            status=400,
        )

    paginator = Paginator(query.apply(items), query.cleaned_data["page_size"] or 50)
    try:
        page = paginator.page(query.cleaned_data["page"] or 1)
    except EmptyPage:
        return JsonResponse({"error": "page_not_found"}, status=404)

    assert isinstance(page.object_list, QuerySet)
    return JsonResponse(
        {
            "run": run_metadata(run),
            "pagination": {
                "page": page.number,
                "page_size": paginator.per_page,
                "total_results": paginator.count,
                "total_pages": paginator.num_pages,
            },
            "results": [
                result_record(row) for row in saved_results(run, items=page.object_list)
            ],
        },
        json_dumps_params={"ensure_ascii": False},
        headers={"Cache-Control": "private, max-age=300"},
    )
