from django.http import HttpRequest, HttpResponse
from django.utils.encoding import iri_to_uri
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods
from django.views.i18n import set_language


@require_http_methods(["GET", "HEAD", "POST"])
def switch_language(request: HttpRequest) -> HttpResponse:
    response = set_language(request)
    next_path = request.POST.get("next", "")
    if (
        response.has_header("Location")
        and next_path.startswith("/")
        and url_has_allowed_host_and_scheme(next_path, allowed_hosts=set())
    ):
        # Django's locale reversal rebuilds record URLs from the UUID and drops the slug.
        response["Location"] = iri_to_uri(next_path)
    return response
