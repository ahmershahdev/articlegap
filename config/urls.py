from django.urls import path
from django.views.i18n import set_language

from accounts.views import callback, sign_out, start_sign_in
from config.health import health
from config.metadata import favicon, robots, sitemap
from gaps.micro_tasks import work_list_micro_tasks
from gaps.progress import work_list_progress
from gaps.views import gap_run, gap_run_export, gap_search
from gaps.work_items import work_item_detail
from gaps.work_lists import create_work_list, my_work_lists, work_list_detail

urlpatterns = [
    path("", gap_search, name="gap-search"),
    path("favicon.ico", favicon, name="favicon"),
    path("robots.txt", robots, name="robots"),
    path("sitemap.xml", sitemap, name="sitemap"),
    path("healthz/", health, name="health"),
    path("language/", set_language, name="set_language"),
    path("auth/wikimedia/sign-in/", start_sign_in, name="wikimedia-sign-in"),
    path("auth/wikimedia/callback/", callback, name="wikimedia-callback"),
    path("auth/sign-out/", sign_out, name="sign-out"),
    path("runs/<uuid:run_id>/", gap_run, name="gap-run"),
    path(
        "runs/<uuid:run_id>/work-lists/new/", create_work_list, name="work-list-create"
    ),
    path(
        "runs/<uuid:run_id>/export/<str:format_name>/",
        gap_run_export,
        name="gap-run-export",
    ),
    path("work-lists/", my_work_lists, name="my-work-lists"),
    path("work-lists/<uuid:list_id>/", work_list_detail, name="work-list-detail"),
    path(
        "work-lists/<uuid:list_id>/micro-tasks.csv",
        work_list_micro_tasks,
        name="work-list-micro-tasks",
    ),
    path(
        "work-lists/<uuid:list_id>/progress/",
        work_list_progress,
        name="work-list-progress",
    ),
    path(
        "work-lists/<uuid:list_id>/items/<int:item_id>/",
        work_item_detail,
        name="work-item-detail",
    ),
]
