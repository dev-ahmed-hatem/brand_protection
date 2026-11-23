"""The request principal, bound to a context variable.

Every authorisation and isolation decision in the system reads from here.
Three properties are load-bearing:

1. There is no ambient default tenant. An unbound context resolves to a
   principal with ``tenant_id is None`` and ``cross_tenant is False``, and the
   scoping layer turns that into an empty queryset — mirroring what
   PostgreSQL RLS does with an unset ``app.tenant_id``. Forgetting to bind a
   tenant therefore returns nothing, never everything.

2. Crossing tenants is explicit. Operator roles legitimately span tenants,
   but they do not get it by default: a caller must enter
   :func:`cross_tenant_read`, which names a reason that lands in the audit
   trail (Architecture §5, "cross-Tenant aggregate views use a dedicated,
   explicitly audited read path").

3. It is a ``ContextVar``, not thread-local, so it survives async views and is
   correctly isolated per task in a Celery worker.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace

# Operator roles span tenants; tenant roles never do. Kept here rather than in
# accounts because the scoping layer must not import a concrete app.
OPERATOR_ROLES = frozenset({"super_admin", "operator_admin", "analyst", "approver"})
TENANT_ROLES = frozenset({"client_admin", "client_viewer"})
ALL_ROLES = OPERATOR_ROLES | TENANT_ROLES | frozenset({"api_service"})


#: Actor kinds. ``anonymous`` is the default and is deliberately *not*
#: ``system``: a trusted internal principal and an unauthenticated request
#: must never be the same thing. Making ``system`` the default would mean an
#: unbound context — which is what an unauthenticated request produces —
#: satisfied every capability check in the permission matrix.
ANONYMOUS_ACTOR = "anonymous"
USER_ACTOR = "user"
AGENT_ACTOR = "agent"
SYSTEM_ACTOR = "system"


@dataclass(frozen=True, slots=True)
class Principal:
    """Who is acting, on whose behalf, and with what reach.

    The defaults describe an unauthenticated caller: no actor, no role, no
    tenant, no entitlement to widen. Every property below is written so that
    this default is the *least* privileged value the type can hold, because
    it is the value a forgotten binding produces.
    """

    actor_type: str = ANONYMOUS_ACTOR  # anonymous | user | agent | system
    actor_id: str | None = None
    actor_label: str = "anonymous"
    role: str | None = None
    scope: str = "anonymous"  # anonymous | operator | tenant | system
    tenant_id: str | None = None
    cross_tenant: bool = False
    cross_tenant_reason: str | None = None
    correlation_id: str = ""
    api_key_id: str | None = None
    source_ip: str | None = None

    @property
    def is_operator(self) -> bool:
        return self.scope == "operator"

    @property
    def is_system(self) -> bool:
        return self.actor_type == SYSTEM_ACTOR

    @property
    def is_agent(self) -> bool:
        return self.actor_type == AGENT_ACTOR

    @property
    def is_authenticated(self) -> bool:
        return self.actor_type != ANONYMOUS_ACTOR

    def has_role(self, *roles: str) -> bool:
        return self.role in roles

    def may_span_tenants(self) -> bool:
        """True when this principal is *permitted* to read across tenants.

        Permission is not the same as doing it: ``cross_tenant`` must also be
        switched on for the scoping layer to widen a query.
        """
        return self.is_system or self.role in OPERATOR_ROLES

    def audit_actor_type(self) -> str:
        """The actor kind to record in the audit trail.

        The audit vocabulary has three kinds — user, agent, system — and the
        frontend's ``AuditEntry`` type is exhaustive over them, so there is no
        fourth to add. An anonymous action is therefore recorded as a system
        action with an ``anonymous`` label, which is how a failed sign-in is
        already attributed: the actor is genuinely not a person, and the
        label says so.
        """
        return SYSTEM_ACTOR if self.actor_type == ANONYMOUS_ACTOR else self.actor_type


ANONYMOUS = Principal()

_principal: ContextVar[Principal] = ContextVar("bp_principal", default=ANONYMOUS)

#: Callables notified whenever the bound principal changes.
#:
#: This exists for one reason: on PostgreSQL the tenant context also lives in
#: a session GUC that row-level security reads, and that GUC has to follow
#: every narrowing and widening the Python context does — not just the one the
#: middleware performs at the start of a request. A worker entering
#: ``tenant_context()``, or an operator screen entering
#: ``cross_tenant_read()``, must move the database's view with it or the two
#: layers disagree and the stricter one wins silently.
#:
#: Registered by apps.common.apps.CommonConfig.ready() so that this module
#: keeps no import on the database layer.
_listeners: list[Callable[[Principal], None]] = []


def register_principal_listener(listener: Callable[[Principal], None]) -> None:
    if listener not in _listeners:
        _listeners.append(listener)


def _notify(principal: Principal) -> None:
    for listener in _listeners:
        listener(principal)


def current_principal() -> Principal:
    return _principal.get()


def current_tenant_id() -> str | None:
    return _principal.get().tenant_id


def new_correlation_id() -> str:
    return uuid.uuid4().hex


@contextmanager
def use_principal(principal: Principal) -> Iterator[Principal]:
    """Bind a principal for the duration of the block.

    Restoring the previous principal on the way out is as important as setting
    the new one: a widened read that leaked past its block would turn every
    later query in the request into a cross-tenant one.
    """
    token = _principal.set(principal)
    _notify(principal)
    try:
        yield principal
    finally:
        _principal.reset(token)
        _notify(_principal.get())


@contextmanager
def tenant_context(tenant_id: str | None, **overrides: object) -> Iterator[Principal]:
    """Narrow (or set) the bound tenant, keeping the rest of the principal.

    Worker code that processes one tenant's work wraps it in this, which is
    what makes a Celery task obey the same isolation rules as a request.
    """
    base = _principal.get()
    narrowed = replace(
        base,
        tenant_id=str(tenant_id) if tenant_id is not None else None,
        cross_tenant=False,
        cross_tenant_reason=None,
        **overrides,  # type: ignore[arg-type]
    )
    with use_principal(narrowed) as p:
        yield p


@contextmanager
def cross_tenant_read(reason: str) -> Iterator[Principal]:
    """Widen a read to every tenant the principal is entitled to see.

    Refused for tenant-scoped principals, which is the control behind
    AC-M2-06: a portal user cannot reach another tenant even if a handler
    forgets to pass a tenant id. The reason is recorded by the API layer as a
    ``data_access`` audit event.
    """
    base = _principal.get()
    if not base.may_span_tenants():
        raise PermissionError(
            f"Principal with role {base.role!r} may not read across tenants"
        )
    widened = replace(base, cross_tenant=True, cross_tenant_reason=reason, tenant_id=None)
    with use_principal(widened) as p:
        yield p


@contextmanager
def system_context(
    reason: str = "internal",
    *,
    tenant_id: str | None = None,
    actor_label: str = "system",
) -> Iterator[Principal]:
    """A trusted internal principal, for migrations, seeds and scheduled work.

    Only ever entered from code paths that are not driven by a request. It
    spans tenants when no tenant id is given, because a scheduler legitimately
    has to look at all of them.
    """
    principal = Principal(
        actor_type="system",
        actor_id=None,
        actor_label=actor_label,
        role=None,
        scope="system",
        tenant_id=str(tenant_id) if tenant_id is not None else None,
        cross_tenant=tenant_id is None,
        cross_tenant_reason=reason if tenant_id is None else None,
        correlation_id=_principal.get().correlation_id or new_correlation_id(),
    )
    with use_principal(principal) as p:
        yield p


@contextmanager
def agent_context(tenant_id: str, agent_name: str) -> Iterator[Principal]:
    """A service principal scoped to one tenant for one task (FR-RBAC-03).

    An agent can never read across tenants: ``cross_tenant`` is false and
    ``may_span_tenants`` is false for an agent actor, so widening is refused
    rather than merely unused.
    """
    principal = Principal(
        actor_type="agent",
        actor_id=agent_name,
        actor_label=agent_name,
        role=None,
        scope="tenant",
        tenant_id=str(tenant_id),
        cross_tenant=False,
        correlation_id=_principal.get().correlation_id or new_correlation_id(),
    )
    with use_principal(principal) as p:
        yield p
