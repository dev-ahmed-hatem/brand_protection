"""URL configuration.

Three surfaces, deliberately separated:

``/api/v1/``   the versioned REST API the console, the portal and machine
               clients all use.
``/admin/``    the Django back office. An internal configuration tool gated on
               role and MFA (ADR-001), never a product surface and never
               reachable by a tenant user.
``/healthz``   an unauthenticated liveness probe, so uptime checking does not
               need a credential.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib import admin
from django.http import HttpRequest, JsonResponse
from django.urls import path

from config.api import api, mount_routers

mount_routers()

admin.site.site_header = f"{settings.BRAND['name']} — {settings.BRAND['tagline']}"
admin.site.site_title = settings.BRAND["name"]
admin.site.index_title = "Operator back office"


def healthz(request: HttpRequest) -> JsonResponse:
    """Liveness only: it says the process is up, not that it is healthy.

    Deeper checks (database, broker, adapters) live behind
    /api/v1/integrations/health, which is authenticated because it reports
    the state of named third parties and their quotas.
    """
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("api/v1/", api.urls),
    path("admin/", admin.site.urls),
]
