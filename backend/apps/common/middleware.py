"""Request middleware: correlation ids and principal binding.

The principal is resolved once, here, and everything downstream — the scoping
manager, the audit writer, the logger — reads it from the context variable
rather than from the request object. That is what lets a Celery task run the
same service functions under the same rules with no request in sight.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import ExitStack

from django.db import transaction
from django.http import HttpRequest, HttpResponse

from .context import Principal, current_principal, new_correlation_id, use_principal
from .db import guc_enabled

CORRELATION_HEADER = "HTTP_X_CORRELATION_ID"
CORRELATION_RESPONSE_HEADER = "X-Correlation-Id"


class CorrelationIdMiddleware:
    """Attach a correlation id to the request, honouring an inbound one.

    An inbound id is accepted so a tenant SIEM or an API client can trace a
    call end to end, but it is length-capped and stripped of anything that is
    not hex-ish, because it ends up in log lines and audit rows.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        inbound = request.META.get(CORRELATION_HEADER, "")
        cleaned = "".join(c for c in inbound if c.isalnum() or c in "-_")[:64]
        correlation_id = cleaned or new_correlation_id()

        request.correlation_id = correlation_id  # type: ignore[attr-defined]

        principal = Principal(correlation_id=correlation_id)
        with use_principal(principal):
            response = self.get_response(request)

        response[CORRELATION_RESPONSE_HEADER] = correlation_id
        return response


def client_ip(request: HttpRequest) -> str | None:
    """The caller's address, trusting X-Forwarded-For only behind the proxy.

    Only the left-most entry is taken, and only when the deployment says it is
    behind a reverse proxy; otherwise the header is attacker-controlled and
    would put a forged address into the audit trail.
    """
    from django.conf import settings

    if getattr(settings, "USE_X_FORWARDED_HOST", False):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip()[:45] or None
    return request.META.get("REMOTE_ADDR")


class PrincipalContextMiddleware:
    """Resolve the authenticated principal and bind its tenant.

    Resolution order and why it is this order:

    * A session-authenticated user is the ordinary case for the console and
      the portal.
    * An API key is resolved by the Ninja auth class rather than here, because
      it applies to one router and must not grant a session.
    * Anything else stays anonymous, and anonymous means no tenant, which the
      scoping layer turns into zero rows.

    A tenant user is bound to *their own* tenant, taken from the user record
    and never from the request. That is the control behind FR-POR-02: a portal
    user cannot be pointed at another tenant by editing a URL, because the URL
    is not consulted. Operator users start unbound and widen or pivot
    explicitly in the API layer.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        principal = self._resolve(request)
        request.principal = principal  # type: ignore[attr-defined]

        with ExitStack() as stack:
            # The transaction is opened *before* the principal is bound, in
            # that order deliberately: SET LOCAL is transaction-scoped, so
            # binding first would issue the GUC outside any transaction and it
            # would be discarded before the view ran. Opening first means the
            # principal listener registered by CommonConfig.ready() lands the
            # GUC inside the transaction that the view will use.
            if guc_enabled():
                stack.enter_context(transaction.atomic())

            stack.enter_context(use_principal(principal))

            return self.get_response(request)

    def _resolve(self, request: HttpRequest) -> Principal:
        correlation_id = (
            getattr(request, "correlation_id", "") or current_principal().correlation_id
        )
        user = getattr(request, "user", None)

        if user is None or not user.is_authenticated:
            return Principal(correlation_id=correlation_id, source_ip=client_ip(request))

        return Principal(
            actor_type="user",
            actor_id=str(user.pk),
            actor_label=user.get_full_name() or user.email,
            role=user.role,
            scope=user.scope,
            # Tenant users are pinned to their own tenant. Operator users are
            # unbound until a handler narrows or widens deliberately.
            tenant_id=str(user.tenant_id) if user.tenant_id else None,
            cross_tenant=False,
            correlation_id=correlation_id,
            source_ip=client_ip(request),
        )
