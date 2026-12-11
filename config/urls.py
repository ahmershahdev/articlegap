from django.urls import path

from gaps.views import gap_search

urlpatterns = [path("", gap_search, name="gap-search")]
