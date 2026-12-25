from importlib import import_module

from django.conf import settings
from django.db import DatabaseError
from django.http import FileResponse, Http404
from django.urls import path, re_path
from django.views.decorators.http import require_safe

from common.db import SYSTEM, Problem, active
from common.web import api
from domains import models as m


@api.get("/health/live", auth=None)
def live(request):
    return {"status": "live"}


@api.get("/health/ready", auth=None)
def ready(request):
    try:
        if (
            active(m.Account, id=SYSTEM, account_kind="service").exists()
            and active(m.SitePolicy).exists()
        ):
            return {"status": "ready"}
    except DatabaseError as exc:
        request.error_category = type(exc).__name__
    raise Problem(503, "unavailable", "尚未就绪")


for module in [
    "accounts",
    "files",
    "connections",
    "documents",
    "tasks",
    "flows",
    "story",
    "edit",
    "studies",
    "memory",
    "ops",
    "trash",
    "search",
    "transfer",
    "resources",
    "review",
    "automation",
    "presets",
    "planning",
    "discussions",
    "api",
    "agents",
    "agent_templates",
]:
    import_module(f"domains.{module}")


@require_safe
def web(request, asset=None, entry="index.html"):
    root = settings.WEB_ROOT
    if not root:
        raise Http404
    file = root / "assets" / asset if asset else root / entry
    if not file.resolve().is_relative_to(root) or not file.is_file():
        raise Http404
    response = FileResponse(file.open("rb"))
    if asset:
        response["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


urlpatterns = [
    path("api/v1/", api.urls),
    path("offline.js", web, {"entry": "offline.js"}),
    re_path(
        r"^assets/(?P<asset>[a-zA-Z0-9_-]+-[a-zA-Z0-9_-]+[.](?:js|css|png|svg|webp|woff2))$", web
    ),
    re_path(r"^(?!(?:api|assets)(?:/|$))[a-zA-Z0-9_/-]*$", web),
]
