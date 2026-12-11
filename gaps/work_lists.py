from itertools import batched
from uuid import UUID

from django import forms
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, QuerySet
from django.http import HttpRequest, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_http_methods, require_safe

from accounts.models import User

from .filters import filter_items
from .models import GapItem, GapRun, RunStatus, WorkItem, WorkList
from .runs import saved_items


class WorkListForm(forms.Form):
    name = forms.CharField(label=_("Work list name"), max_length=120)


@transaction.atomic
def _save_work_list(
    run: GapRun, organiser: User, name: str, items: QuerySet[GapItem]
) -> WorkList:
    work_list = WorkList.objects.create(run=run, organiser=organiser, name=name)
    ids = items.values_list("pk", flat=True).iterator(chunk_size=1000)
    for batch in batched(ids, 1000):
        WorkItem.objects.bulk_create(
            [WorkItem(work_list=work_list, gap_id=gap_id) for gap_id in batch]
        )
    return work_list


@require_http_methods(["GET", "POST", "HEAD"])
def create_work_list(request: HttpRequest, run_id: UUID) -> HttpResponse:
    if request.method == "POST" and not request.user.is_authenticated:
        return HttpResponseForbidden(_("Sign in to create a work list."))

    run = get_object_or_404(GapRun, pk=run_id, status=RunStatus.COMPLETED)
    filters, items = filter_items(saved_items(run), request.GET)
    form = WorkListForm(request.POST if request.method == "POST" else None)
    count = items.count() if items is not None else 0
    if (
        count
        and items is not None
        and request.user.is_authenticated
        and form.is_valid()
    ):
        work_list = _save_work_list(run, request.user, form.cleaned_data["name"], items)
        return redirect("work-list-detail", list_id=work_list.url_key)

    return render(
        request,
        "gaps/work_list_create.html",
        {
            "run": run,
            "count": count,
            "form": form,
            "filter_errors": filters.errors,
            "results_url": reverse("gap-run", args=[run.url_key], query=request.GET),
        },
        status=400 if items is None or request.method == "POST" else 200,
    )


@require_safe
def my_work_lists(request: HttpRequest) -> HttpResponse:
    if not request.user.is_authenticated:
        return render(request, "gaps/my_work_lists.html")
    lists = (
        WorkList.objects.filter(
            Q(organiser=request.user) | Q(pk__in=request.user.joined_lists.values("pk"))
        )
        .select_related("run")
        .order_by("-created_at", "pk")
    )
    page = Paginator(lists, 50).get_page(request.GET.get("page"))
    return render(request, "gaps/my_work_lists.html", {"page": page})


@require_http_methods(["GET", "POST", "HEAD"])
def work_list_detail(request: HttpRequest, list_id: UUID) -> HttpResponse:
    work_list = get_object_or_404(
        WorkList.objects.select_related("run", "organiser"), pk=list_id
    )
    user = request.user
    if request.method == "POST":
        if not user.is_authenticated:
            return HttpResponseForbidden(_("Sign in to join this work list."))
        if work_list.organiser_id != user.pk:
            work_list.editors.add(user)
        return redirect("work-list-detail", list_id=work_list.url_key)

    role = work_list.role_for(user) if user.is_authenticated else None
    items = work_list.items.select_related("gap", "claimed_by").order_by(
        "gap__rank", "pk"
    )
    page = Paginator(items, 50).get_page(request.GET.get("page"))
    response = render(
        request,
        "gaps/work_list_detail.html",
        {
            "work_list": work_list,
            "role": role,
            "page": page,
            "share_url": request.build_absolute_uri(
                reverse("work-list-detail", args=[work_list.url_key])
            ),
        },
    )
    response["X-Robots-Tag"] = "noindex"
    response["Referrer-Policy"] = "same-origin"
    return response
