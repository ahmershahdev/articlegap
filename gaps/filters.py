from typing import Any, cast

from django import forms
from django.db.models import QuerySet
from django.http import QueryDict

from .models import GapItem
from .sources.wikipedia import category_key


class ResultFilters(forms.Form):
    importance = forms.ChoiceField(required=False)
    quality = forms.ChoiceField(label="Quality class", required=False)
    min_views = forms.IntegerField(
        label="Minimum views", min_value=0, max_value=2**63 - 1, required=False
    )
    min_length = forms.IntegerField(
        label="Minimum length (bytes)", min_value=0, max_value=2**31 - 1, required=False
    )
    max_length = forms.IntegerField(
        label="Maximum length (bytes)", min_value=0, max_value=2**31 - 1, required=False
    )
    category = forms.CharField(
        label="Topic category",
        max_length=255,
        required=False,
        help_text="Exact Wikipedia category, with or without the Category: prefix.",
    )

    def __init__(self, items: QuerySet[GapItem], data: QueryDict | None) -> None:
        super().__init__(data)
        for key, label in (
            ("importance", "Any importance"),
            ("quality", "Any quality class"),
        ):
            values = items.order_by(key).values_list(key, flat=True).distinct()
            cast(forms.ChoiceField, self.fields[key]).choices = [
                ("", label),
                *((value, value) for value in values),
            ]

    def clean_category(self) -> str:
        value: str = self.cleaned_data["category"]
        key = category_key(value)
        if value and not key:
            raise forms.ValidationError("Enter a category name.")
        return key

    def clean(self) -> dict[str, Any]:
        cleaned = self.cleaned_data
        minimum = cleaned.get("min_length")
        maximum = cleaned.get("max_length")
        if minimum is not None and maximum is not None and minimum > maximum:
            self.add_error(
                "max_length", "Maximum length must be at least the minimum length."
            )
        return cleaned

    def apply(self, items: QuerySet[GapItem]) -> QuerySet[GapItem]:
        criteria = {
            "importance": self.cleaned_data["importance"],
            "quality": self.cleaned_data["quality"],
            "total_views__gte": self.cleaned_data["min_views"],
            "length_bytes__gte": self.cleaned_data["min_length"],
            "length_bytes__lte": self.cleaned_data["max_length"],
            "categories__key": self.cleaned_data["category"],
        }
        return items.filter(
            **{
                name: value
                for name, value in criteria.items()
                if value is not None and value != ""
            }
        )


def filter_items(
    items: QuerySet[GapItem], query: QueryDict
) -> tuple[ResultFilters, QuerySet[GapItem] | None]:
    form = ResultFilters(items, query or None)
    if not form.is_bound:
        return form, items
    return form, form.apply(items) if form.is_valid() else None
