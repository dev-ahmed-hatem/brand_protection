"""The versioned REST API root.

``/api/v1/`` with auto-generated OpenAPI, as the proposal commits to. Routers
are mounted per module, which keeps the API surface aligned with the module
boundaries in Architecture §2 rather than cutting across them.

Authentication is session-based for the console and the portal, and API-key
based for machine clients (FR-API-03). The two are separate auth classes on
separate routers rather than one permissive class, so a stolen API key cannot
reach an endpoint that was only ever meant for a signed-in human.

CSRF is enforced by the session auth class rather than by a flag on the API.
django-ninja marks its views csrf-exempt by default, which is right for a
bearer-token API and wrong for a cookie-authenticated one — so the cookie path
carries ``csrf = True`` on its auth class and the API-key path does not.
"""

from __future__ import annotations

from django.conf import settings
from django.http import HttpRequest
from ninja import NinjaAPI
from ninja.errors import AuthenticationError, ValidationError

from apps.common.errors import DomainError
from apps.common.scoping import TenantScopingError

api = NinjaAPI(
    title=f"{settings.BRAND['name']} {settings.BRAND['tagline']} API",
    version="1.0.0",
    description=(
        "Operator console and client portal API. Every endpoint is tenant "
        "scoped server-side; a tenant id in a path or query narrows a view "
        "and is never the isolation control."
    ),
    urls_namespace="api_v1",
    docs_url="/docs",
)


# ── Error handling ────────────────────────────────────────────────────────
# One envelope for every failure, in both languages, so the console can render
# a server error in the user's locale without a second round trip.


@api.exception_handler(DomainError)
def on_domain_error(request: HttpRequest, exc: DomainError):  # type: ignore[no-untyped-def]
    headers = {}
    retry_after = getattr(exc, "retry_after", None)
    if retry_after:
        headers["Retry-After"] = str(retry_after)
    response = api.create_response(request, exc.as_dict(), status=exc.status)
    for key, value in headers.items():
        response[key] = value
    return response


@api.exception_handler(TenantScopingError)
def on_scoping_error(request: HttpRequest, exc: TenantScopingError):  # type: ignore[no-untyped-def]
    # A scoping refusal is a bug or an attack, never routine. It is logged at
    # warning with the principal attached and reported as a flat 403 — the
    # caller is told nothing about what they nearly reached.
    import logging

    logging.getLogger(__name__).warning("tenant scoping refused: %s", exc)
    return api.create_response(
        request,
        {
            "code": "permission_denied",
            "message": "Not permitted.",
            "messageAr": "غير مصرح.",
        },
        status=403,
    )


@api.exception_handler(AuthenticationError)
def on_auth_error(request: HttpRequest, exc: AuthenticationError):  # type: ignore[no-untyped-def]
    return api.create_response(
        request,
        {
            "code": "authentication_required",
            "message": "Sign in to continue.",
            "messageAr": "تسجيل الدخول مطلوب.",
        },
        status=401,
    )


@api.exception_handler(ValidationError)
def on_validation_error(request: HttpRequest, exc: ValidationError):  # type: ignore[no-untyped-def]
    return api.create_response(
        request,
        {
            "code": "validation_failed",
            "message": "Some of those values are not valid.",
            "messageAr": "بعض القيم المدخلة غير صحيحة.",
            "detail": {"errors": exc.errors},
        },
        status=422,
    )


def mount_routers() -> None:
    """Attach every module router.

    Imported lazily from ``config.urls`` so that importing this module does
    not pull in every app at settings-load time, which would make a circular
    import between a router and its own app's services very easy to create.
    """
    from apps.accounts.api import auth_router, me_router, users_router
    from apps.agents.api import agents_router
    from apps.assets.api import assets_router
    from apps.audit.api import audit_router
    from apps.cases.api import cases_router, findings_router
    from apps.comms.api import notifications_router
    from apps.detection.api import detection_router
    from apps.escalation.api import escalation_router
    from apps.evidence.api import evidence_router
    from apps.integrations.api import integrations_router, public_router
    from apps.reporting.api import reports_router
    from apps.scoring.api import scoring_router
    from apps.takedown.api import takedown_router
    from apps.tenancy.api import platform_router, tenants_router

    api.add_router("/auth", auth_router, tags=["auth"])
    api.add_router("/me", me_router, tags=["me"])
    api.add_router("/users", users_router, tags=["users"])
    api.add_router("/tenants", tenants_router, tags=["tenants"])
    api.add_router("/platform", platform_router, tags=["platform"])
    api.add_router("/assets", assets_router, tags=["assets"])
    api.add_router("/detection", detection_router, tags=["detection"])
    api.add_router("/evidence", evidence_router, tags=["evidence"])
    api.add_router("/scoring", scoring_router, tags=["scoring"])
    api.add_router("/findings", findings_router, tags=["findings"])
    api.add_router("/cases", cases_router, tags=["cases"])
    api.add_router("/agents", agents_router, tags=["agents"])
    api.add_router("/escalations", escalation_router, tags=["escalation"])
    api.add_router("/takedowns", takedown_router, tags=["takedown"])
    api.add_router("/reports", reports_router, tags=["reporting"])
    api.add_router("/notifications", notifications_router, tags=["comms"])
    api.add_router("/audit", audit_router, tags=["audit"])
    api.add_router("/integrations", integrations_router, tags=["integrations"])

    # The client portal. Mounted by the cases module, which declares its path
    # next to the handlers that serve it.
    from apps.cases.api import register_portal

    register_portal(api)

    # Machine clients: API-key authenticated, narrower surface (FR-API-03).
    api.add_router("/public", public_router, tags=["public"])
