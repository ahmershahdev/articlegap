from uuid import UUID

from django import forms
from django.db import transaction
from django.db.models import F
from django.http import HttpRequest, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_http_methods

from accounts.models import User

from .models import WorkClaim, WorkItem


class WorkItemActionForm(forms.Form):
    action = forms.ChoiceField(
        choices=(
            ("claim", _("Claim")),
            ("release", _("Release")),
            ("note", _("Save note")),
        )
    )
    revision = forms.IntegerField(min_value=0, max_value=2**63 - 1)
    note = forms.CharField(
        label=_("Shared note"),
        max_length=1000,
        required=False,
        help_text=_("Anyone with the work list link can read this note."),
        widget=forms.Textarea(attrs={"rows": 4}),
    )


@transaction.atomic
def _apply_action(item: WorkItem, user: User, form: WorkItemActionForm) -> bool:
    items = WorkItem.objects.filter(
        pk=item.pk,
        revision=form.cleaned_data["revision"],
        publication_detected_at__isnull=True,
    )
    next_revision = F("revision") + 1
    action = form.cleaned_data["action"]
    if action == "claim":
        if not items.filter(claimed_by__isnull=True).update(
            claimed_by=user, revision=next_revision
        ):
            return False
        WorkClaim.objects.create(work_item=item, editor=user)
        return True

    owned_items = items.filter(claimed_by=user)
    if action == "release":
        return bool(owned_items.update(claimed_by=None, revision=next_revision))

    return bool(
        owned_items.update(note=form.cleaned_data["note"], revision=next_revision)
    )


@require_http_methods(["GET", "POST", "HEAD"])
def work_item_detail(request: HttpRequest, list_id: UUID, item_id: int) -> HttpResponse:
    item = get_object_or_404(
        WorkItem.objects.select_related("work_list__run", "gap", "claimed_by"),
        pk=item_id,
        work_list_id=list_id,
    )
    user = request.user
    role = item.work_list.role_for(user) if user.is_authenticated else None
    page = request.GET.get("page")
    query = {"page": page} if page else None
    list_key = item.work_list.url_key
    form = WorkItemActionForm(request.POST if request.method == "POST" else None)
    status = 200

    if request.method == "POST":
        if not user.is_authenticated or role is None:
            return HttpResponseForbidden(_("Join the work list to change this item."))

        status = 400
        if form.is_valid():
            if _apply_action(item, user, form):
                return redirect(
                    reverse("work-item-detail", args=[list_key, item_id], query=query)
                )
            status = 409
            item.refresh_from_db()

    can_edit_note = (
        item.publication_detected_at is None
        and role is not None
        and item.claimed_by_id == user.pk
    )
    editing_note = request.POST.get("action") == "note"
    note_form = (
        form if editing_note else WorkItemActionForm(initial={"note": item.note})
    )
    response = render(
        request,
        "gaps/work_item_detail.html",
        {
            "item": item,
            "role": role,
            "can_edit_note": can_edit_note,
            "note_field": note_form["note"],
            "saved_note": item.note if not can_edit_note or editing_note else "",
            "form": form,
            "conflict": status == 409,
            "list_url": reverse(
                "work-list-detail",
                args=[list_key],
                query=query,
                fragment=f"work-item-{item.pk}",
            ),
        },
        status=status,
    )
    response["X-Robots-Tag"] = "noindex"
    response["Referrer-Policy"] = "same-origin"
    return response
