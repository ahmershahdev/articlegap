from django.urls import path

from gaps.views import gap_run, gap_run_export, gap_search

urlpatterns = [
    path("", gap_search, name="gap-search"),
    path("runs/<uuid:run_id>/", gap_run, name="gap-run"),
    path(
        "runs/<uuid:run_id>/export/<str:format_name>/",
        gap_run_export,
        name="gap-run-export",
    ),
]
