from collections.abc import Callable

from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.http import require_safe

SITE_ORIGIN = "https://articlegap.ahmershah.dev"
MAINTAINER_SITE = "https://ahmershah.dev"
MAINTAINER_EMAIL = "support@ahmershah.dev"


def _is_public_home(request: HttpRequest) -> bool:
    return request.method in {"GET", "HEAD"} and request.path == reverse("gap-search")


def site_metadata(request: HttpRequest) -> dict[str, str | bool]:
    return {
        "site_origin": SITE_ORIGIN,
        "site_home": SITE_ORIGIN + reverse("gap-search"),
        "maintainer_site": MAINTAINER_SITE,
        "maintainer_email": MAINTAINER_EMAIL,
        "public_home": _is_public_home(request),
    }


def search_indexing(
    get_response: Callable[[HttpRequest], HttpResponse],
) -> Callable[[HttpRequest], HttpResponse]:
    def middleware(request: HttpRequest) -> HttpResponse:
        response = get_response(request)
        route = request.resolver_match.url_name if request.resolver_match else None
        if not _is_public_home(request) and route not in {
            "robots",
            "sitemap",
            "favicon",
        }:
            response.setdefault("X-Robots-Tag", "noindex")
        return response

    return middleware


@require_safe
def robots(request: HttpRequest) -> HttpResponse:
    sitemap_url = SITE_ORIGIN + reverse("sitemap")
    return HttpResponse(
        f"User-agent: *\nAllow: /\nSitemap: {sitemap_url}\n",
        content_type="text/plain; charset=utf-8",
    )


@require_safe
def sitemap(request: HttpRequest) -> HttpResponse:
    return render(
        request, "site/sitemap.xml", content_type="application/xml; charset=utf-8"
    )


@require_safe
def favicon(request: HttpRequest) -> HttpResponse:
    return redirect(static("site/favicon.ico"))
