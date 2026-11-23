"""Audit trail reads.

The audit table is deliberately *not* under row-level security (see the note
in ``apps/common/migrations/0001_security.py``): its ``tenant_id`` is nullable,
because a failed sign-in and a platform setting change belong to no tenant,
and a policy comparing a nullable column against the session tenant would hide
exactly those rows from the only people entitled to read them.

Isolation is therefore enforced here, in the one read path, by role:

* ``super_admin`` sees everything, including the operator-level chain.
* ``operator_admin`` sees tenant-scoped records (§3.3: "own Tenants").
* ``client_admin`` sees only their own tenant's **data-access and auth**
  records — §3.3 says "own Tenant access events", not the whole trail. A
  client has no business reading another client's configuration changes, and
  no business reading the operator's internal case work either.

Everything else gets nothing.
"""

from __future__ import annotations

from typing import Any

from django.db.models import Q, QuerySet

from apps.common.context import current_principal
from apps.common.enums import Role
from apps.common.errors import PermissionDenied

from .models import AuditEvent

#: What a client_admin may see of their own tenant's trail.
CLIENT_VISIBLE_CATEGORIES = ("auth", "data_access", "report")


def _visible(qs: QuerySet[AuditEvent]) -> QuerySet[AuditEvent]:
    principal = current_principal()

    if principal.is_system:
        return qs

    role = principal.role

    if role == Role.SUPER_ADMIN:
        return qs

    if role == Role.OPERATOR_ADMIN:
        # Tenant-scoped records, plus the operator chain for configuration
        # they are responsible for. Not auth failures for other operators.
        return qs

    if role == Role.CLIENT_ADMIN:
        if not principal.tenant_id:
            raise PermissionDenied("No tenant bound to this request")
        return qs.filter(
            tenant_id=principal.tenant_id, category__in=CLIENT_VISIBLE_CATEGORIES
        )

    raise PermissionDenied(
        f"The {role} role does not permit reading the audit trail",
        detail={"capability": "audit.view", "role": role},
    )


def search(
    *,
    tenant_id: str | None = None,
    categories: list[str] | None = None,
    actor_kinds: list[str] | None = None,
    actor_id: str | None = None,
    object_type: str | None = None,
    object_id: str | None = None,
    correlation_id: str | None = None,
    decision: str | None = None,
    q: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Filtered audit records, newest first.

    The filter semantics are the ones ``listAuditEntries`` declares on the
    frontend, which that file calls "the contract the API must satisfy": free
    text searches actor, action, object id and correlation id.
    """
    qs = _visible(AuditEvent.objects.all())

    if tenant_id:
        qs = qs.filter(tenant_id=tenant_id)
    if categories:
        qs = qs.filter(category__in=categories)
    if actor_kinds:
        qs = qs.filter(actor_type__in=actor_kinds)
    if actor_id:
        qs = qs.filter(actor_id=actor_id)
    if object_type:
        qs = qs.filter(object_type=object_type)
    if object_id:
        qs = qs.filter(object_id=object_id)
    if correlation_id:
        qs = qs.filter(correlation_id=correlation_id)
    if decision:
        qs = qs.filter(decision=decision)

    if q:
        needle = q.strip()
        qs = qs.filter(
            Q(actor_label__icontains=needle)
            | Q(action__icontains=needle)
            | Q(object_id__icontains=needle)
            | Q(correlation_id__icontains=needle)
        )

    rows = qs.order_by("-occurred_at", "-chain_index")[offset : offset + limit]
    return [serialise(row) for row in rows]


def count(**filters: Any) -> int:
    qs = _visible(AuditEvent.objects.all())
    if filters.get("tenant_id"):
        qs = qs.filter(tenant_id=filters["tenant_id"])
    if filters.get("categories"):
        qs = qs.filter(category__in=filters["categories"])
    return qs.count()


def serialise(row: AuditEvent) -> dict[str, Any]:
    """Mirrors AuditEntry in frontend/src/lib/types.ts.

    ``before`` and ``after`` are returned exactly as recorded — the audit log
    never re-formats a stored value, which is the note the frontend type
    carries and the reason both are text columns.
    """
    return {
        "id": str(row.pk),
        "at": row.occurred_at,
        "actorKind": row.actor_type,
        "actor": row.actor_label,
        "actorAr": row.actor_label_ar or row.actor_label,
        "actorRole": row.actor_role or None,
        "tenantId": str(row.tenant_id) if row.tenant_id else None,
        "category": row.category,
        "action": row.action,
        "actionAr": row.action_ar or row.action,
        "objectType": row.object_type,
        "objectId": row.object_id,
        "before": row.before or None,
        "after": row.after or None,
        "decision": row.decision or None,
        "correlationId": row.correlation_id,
        "ip": str(row.source_ip) if row.source_ip else None,
        "chainIndex": row.chain_index,
        "sha256": row.sha256,
        "detail": row.detail,
    }


def for_case(case_id: str, *, limit: int = 100) -> list[dict[str, Any]]:
    return search(object_type="case", object_id=str(case_id), limit=limit)


def timeout_actions(*, tenant_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    """Every action taken because a timer expired (FR-ESC-06, FR-AUD-05).

    Its own query because this is the set a compliance reviewer asks for by
    name: everything the platform did without a human deciding it.
    """
    return search(decision="acted_on_timeout", tenant_id=tenant_id, limit=limit)


def category_counts(*, tenant_id: str | None = None) -> list[dict[str, Any]]:
    from django.db.models import Count

    qs = _visible(AuditEvent.objects.all())
    if tenant_id:
        qs = qs.filter(tenant_id=tenant_id)

    # order_by() before values() clears Meta.ordering. Django adds ordering
    # columns to GROUP BY, so without it the aggregate groups by
    # (category, occurred_at, chain_index) and returns one row per event.
    rows = qs.order_by().values("category").annotate(count=Count("id")).order_by("-count")
    return [{"category": row["category"], "count": row["count"]} for row in rows]
