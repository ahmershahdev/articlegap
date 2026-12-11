from django.urls import path

from gaps.views import gap_run, gap_search

urlpatterns = [
    path("", gap_search, name="gap-search"),
    path("runs/<uuid:run_id>/", gap_run, name="gap-run"),
]
