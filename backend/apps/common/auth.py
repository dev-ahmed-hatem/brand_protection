"""API authentication and per-request tenant scoping.

Two auth classes, kept separate on purpose (see ``config/api.py``): a session
class for the console and the portal, and an API-key class for machine
clients. A permissive class that accepted either would mean a stolen API key
could reach endpoints only ever meant for a signed-in human.

The scoping helpers are the other half of this module, and they are where the
isolation story meets the HTTP layer:

``operator_scope``  an operator endpoint. A ``tenant`` query parameter narrows
                    to that tenant; its absence widens to every tenant the
                    principal is entitled to see — through the audited
                    cross-tenant read path, never by accident.
``portal_scope``    a portal endpoint. Always the principal's *own* tenant,
                    taken from the session and never from the request, which
                    is what makes FR-POR-02 structural rather than a check
                    somebody has to remember.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from django.http import HttpRequest
from ninja.security import APIKeyHeader, django_auth

from .context import Principal, cross_tenant_read, tenant_context, use_principal
from .errors import AuthenticationRequired, NotFound, PermissionDenied

#: Django's own session auth. It carries ``csrf = True``, which is what makes
#: the cookie path CSRF-protected — django-ninja marks views csrf-exempt by
#: default, correct for a bearer-token API and wrong for a cookie one.
session_auth = django_auth


class ApiKeyAuth(APIKeyHeader):
    """FR-API-03 — per-tenant machine credential in an ``X-API-Key`` header.

    A header rather than a query parameter: a key in a URL ends up in access
    logs, browser history and referrer headers, which is three copies of a
    credential nobody intended to keep.
    """

    param_name = "X-API-Key"

    def authenticate(self, request: HttpRequest, key: str | None):  # type: ignore[no-untyped-def]
        from apps.integrations.services import authenticate_api_key

        if not key:
            return None

        api_key = authenticate_api_key(key)

        # An API key is scoped to exactly one tenant, so the principal it
        # produces is bound to that tenant and cannot be widened: the
        # `api_service` role is not in OPERATOR_ROLES, so may_span_tenants()
        # is false and `cross_tenant_read` would refuse.
        principal = Principal(
            actor_type="system",
            actor_id=str(api_key.pk),
            actor_label=f"api:{api_key.label}",
            role="api_service",
            scope="tenant",
            tenant_id=str(api_key.tenant_id),
            cross_tenant=False,
            correlation_id=getattr(request, "correlation_id", ""),
            api_key_id=str(api_key.pk),
        )
        request.principal = principal  # type: ignore[attr-defined]
        request.api_key = api_key  # type: ignore[attr-defined]
        return api_key


api_key_auth = ApiKeyAuth()


def require_scope(request: HttpRequest, scope: str) -> None:
    """Check an API key carries a scope (FR-API-03).

    Separate from the role matrix: an API key's reach is its scope list, not a
    role, because a machine client should be grantable read access to findings
    without being granted everything an analyst can do.
    """
    api_key = getattr(request, "api_key", None)
    if api_key is None:
        raise AuthenticationRequired("This endpoint requires an API key")
    if not api_key.has_scope(scope):
        raise PermissionDenied(
            f"This API key does not carry the {scope} scope",
            detail={"required": scope, "granted": api_key.scopes},
        )


# ── Request scoping ───────────────────────────────────────────────────────


def current_user(request: HttpRequest):  # type: ignore[no-untyped-def]
    """The signed-in user, or a refusal.

    Takes no user id and must never take one: a user id in a URL is how an
    IDOR gets built. The note at the top of ``lib/data.ts`` says the same
    thing about ``currentUser()`` on the frontend.
    """
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        raise AuthenticationRequired("Sign in to continue")
    return user


@contextmanager
def operator_scope(
    request: HttpRequest, tenant_id: str | None = None, *, reason: str = "operator view"
) -> Iterator[str | None]:
    """Scope an operator request to one tenant, or to all of them.

    A ``tenant`` of ``None`` widens the read. That widening is recorded as a
    ``data_access`` audit event the first time it happens in a request, which
    is what Architecture §5 means by "cross-Tenant aggregate views use a
    dedicated, explicitly audited read path".
    """
    user = current_user(request)

    # A tenant user reaching an operator endpoint is pinned to their own
    # tenant regardless of what they asked for, and refused if they asked for
    # somebody else's.
    if user.scope == "tenant":
        own = str(user.tenant_id)
        if tenant_id and str(tenant_id) != own:
            raise NotFound("No such tenant")
        with tenant_context(own):
            yield own
        return

    if tenant_id:
        _assert_tenant_exists(tenant_id)
        with tenant_context(str(tenant_id)):
            yield str(tenant_id)
        return

    with cross_tenant_read(reason):
        from apps.audit.services import record_data_access

        record_data_access(reason=reason, object_type="aggregate", scope="all_tenants")
        yield None


@contextmanager
def portal_scope(request: HttpRequest) -> Iterator[str]:
    """Scope a portal request to the signed-in user's own tenant.

    The tenant is read from the session, never from the request. The portal
    screens pass no tenant id at all, and this function would ignore one if
    they did.
    """
    user = current_user(request)

    if user.scope != "tenant" or not user.tenant_id:
        # An operator hitting a portal endpoint has no single tenant to be
        # scoped to, and silently widening would show them portal screens
        # with every client's data mixed together.
        raise PermissionDenied(
            "The client portal is for tenant users. Use the console instead.",
            message_ar="بوابة العميل مخصصة لمستخدمي العميل. استخدم وحدة التحكم.",
        )

    with tenant_context(str(user.tenant_id)) as principal:
        yield str(principal.tenant_id)


@contextmanager
def api_key_scope(request: HttpRequest) -> Iterator[str]:
    """Bind the tenant an API key belongs to."""
    principal = getattr(request, "principal", None)
    if principal is None or not principal.tenant_id:
        raise AuthenticationRequired("This endpoint requires an API key")

    with use_principal(principal):
        yield str(principal.tenant_id)


def _assert_tenant_exists(tenant_id: str) -> None:
    from apps.tenancy.models import Tenant

    exists = Tenant.objects.filter(pk=tenant_id).exists()
    if not exists:
        raise NotFound(f"No tenant {tenant_id}")


def resolve_tenant(tenant_id: str):  # type: ignore[no-untyped-def]
    from apps.tenancy.services import get_tenant

    return get_tenant(tenant_id)
