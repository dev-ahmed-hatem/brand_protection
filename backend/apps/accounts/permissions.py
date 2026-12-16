"""The role permission matrix, transcribed from System Specification §3.3.

This module is the single source of authorisation truth. FR-RBAC-02 is
explicit that every decision is made server-side against the authenticated
principal, and that hiding a control in the UI is never the control — so the
console calls :func:`capabilities_for` purely to decide what to *render*, and
every mutating endpoint independently calls :func:`require`.

Two entries in the matrix are marked with a hard ❌ rather than a blank in the
specification, and they are the ones worth reading twice:

* ``takedown.approve`` — an analyst may draft but never approve (AC-M3-02).
* ``escalation.decide`` — likewise.

A blank means "not part of this role"; the ❌ means separation of duties, and
both resolve to a refusal here.
"""

from __future__ import annotations

from apps.common.context import Principal, current_principal
from apps.common.enums import Role
from apps.common.errors import PermissionDenied

SUPER = Role.SUPER_ADMIN
OPADMIN = Role.OPERATOR_ADMIN
ANALYST = Role.ANALYST
APPROVER = Role.APPROVER
CADMIN = Role.CLIENT_ADMIN
CVIEWER = Role.CLIENT_VIEWER

OPERATOR_ALL = frozenset({SUPER, OPADMIN, ANALYST, APPROVER})
TENANT_ALL = frozenset({CADMIN, CVIEWER})
EVERYONE = OPERATOR_ALL | TENANT_ALL

#: capability -> roles that hold it.
MATRIX: dict[str, frozenset[str]] = {
    # ── Tenant and platform configuration ─────────────────────────────────
    "tenant.manage": frozenset({SUPER, OPADMIN}),
    "quota.override": frozenset({SUPER, OPADMIN}),
    "asset.configure": frozenset({SUPER, OPADMIN}),
    # Not a row in §3.3. "Configure assets & scan cadence" above is the
    # operator's act — adding what we monitor and how often. This is the
    # narrower one FR-EASM-03 and FR-POR-06 ask for: a client saying "that
    # subdomain is ours" about a host *we* discovered and showed them. The
    # client is the only party who actually knows, and confirming feeds the
    # allowlist (AC-M2-05), so withholding it would mean an operator
    # guessing on their behalf. A client_viewer does not hold it, matching
    # the matrix's treatment of remediation.confirm — reading the inventory
    # and changing it are different rights.
    "asset.classify_own": frozenset({SUPER, OPADMIN, CADMIN}),
    # Also not a row in §3.3, and added for the same kind of reason as the one
    # above. FR-TEN-07 puts a self-service tier in scope: a client registers,
    # names the domain they want watched, and expects it to be watched. Without
    # this they could not add it — `asset.configure` is the operator's act and
    # no tenant role holds it — so a self-registered client would have signed up
    # to monitor a domain and then been unable to say which one.
    #
    # Narrower than `asset.configure` in two ways that matter. The portal
    # endpoints take the tenant from the session and never from the request, so
    # this cannot reach another client's inventory; and it does not carry the
    # allowlist, the suppressions or the per-type cadence, which are judgements
    # about detection rather than statements about what the client owns.
    #
    # A client_viewer does not hold it, matching how this matrix treats
    # `remediation.confirm` and `asset.classify_own`: reading an inventory and
    # changing it are different rights.
    "asset.manage_own": frozenset({SUPER, OPADMIN, CADMIN}),
    "escalation.configure": frozenset({SUPER, OPADMIN}),
    "report_template.edit": frozenset({SUPER, OPADMIN}),
    "cc_list.manage": frozenset({SUPER, OPADMIN}),
    "playbook.manage": frozenset({SUPER, OPADMIN}),
    "scoring_rule.manage": frozenset({SUPER, OPADMIN}),
    "integration.manage": frozenset({SUPER, OPADMIN}),
    # "operator_admin ... Cannot change platform-wide system config" (§3.2),
    # which is why this one is narrower than every other configuration entry.
    "platform.configure": frozenset({SUPER}),
    "tenant_key.destroy": frozenset({SUPER}),
    # ── Findings and cases ────────────────────────────────────────────────
    "findings.view_all_tenants": OPERATOR_ALL,
    "findings.view_own_tenant": EVERYONE,
    "case.work": frozenset({SUPER, ANALYST, APPROVER}),
    "case.false_positive": frozenset({SUPER, ANALYST, APPROVER}),
    "case.assign": frozenset({SUPER, ANALYST, APPROVER}),
    # ── Takedown (FR-RBAC-01, AC-M3-02) ───────────────────────────────────
    "takedown.draft": frozenset({SUPER, ANALYST, APPROVER}),
    "takedown.approve": frozenset({SUPER, APPROVER}),
    "takedown.submit": frozenset({SUPER, APPROVER}),
    "escalation.decide": frozenset({SUPER, APPROVER}),
    # ── Reporting ─────────────────────────────────────────────────────────
    "report.generate": OPERATOR_ALL,
    "report.publish": frozenset({SUPER, OPADMIN}),
    "report.download": EVERYONE,
    # ── Data ──────────────────────────────────────────────────────────────
    "remediation.confirm": OPERATOR_ALL | frozenset({CADMIN}),
    "findings.export": OPERATOR_ALL | frozenset({CADMIN}),
    "audit.view": frozenset({SUPER, OPADMIN, CADMIN}),
    "users.manage": frozenset({SUPER, OPADMIN, CADMIN}),
    "agent_output.review": frozenset({SUPER, ANALYST, APPROVER}),
    "operations.view": OPERATOR_ALL,
}


def has(capability: str, principal: Principal | None = None) -> bool:
    """Whether the principal holds a capability.

    The order of these checks is load-bearing. An **anonymous** principal is
    rejected first and unconditionally, because it is the default value of
    the context variable and therefore what a forgotten binding produces: if
    it fell through to the system branch it would hold everything, and the
    least privileged state the type can hold would be the most privileged.

    A **system** principal holds everything: it is internal code running a
    scheduled job, not a person, and it never reaches here from a request.

    An **agent** holds nothing. FR-AI makes agents reasoning-only, so an agent
    that could authorise an action would be a design error.
    """
    p = principal or current_principal()

    # Unknown capabilities are a programming error whoever is asking, so the
    # name is validated before any principal shortcut can skip the lookup.
    if capability not in MATRIX:
        raise KeyError(f"Unknown capability {capability!r}")

    if not p.is_authenticated:
        return False
    if p.is_system:
        return True
    if p.is_agent:
        return False

    return p.role in MATRIX[capability]


def require(capability: str, principal: Principal | None = None) -> None:
    """Refuse unless the principal holds the capability."""
    p = principal or current_principal()
    if has(capability, p):
        return

    if not p.is_authenticated:
        from apps.common.errors import AuthenticationRequired

        raise AuthenticationRequired("Sign in to continue")

    raise PermissionDenied(
        f"The {p.role or p.actor_type} role does not permit {capability}",
        detail={"capability": capability, "role": p.role},
    )


def capabilities_for(principal: Principal | None = None) -> list[str]:
    """Everything this principal holds, for the console to render against.

    Returned to the client so the UI can hide what the user cannot do. It is
    a convenience, never a control: every endpoint checks for itself.
    """
    p = principal or current_principal()
    return sorted(cap for cap in MATRIX if has(cap, p))


def assert_not_self_approval(drafted_by_id: str | None, principal: Principal | None = None) -> None:
    """FR-RBAC-01 — four-eyes on takedown approval.

    Checked here rather than inside the takedown service alone, so the rule
    reads as what it is: an authorisation constraint, not a workflow detail.
    Whether it applies at all is per-tenant (``four_eyes_required``), and
    disabling it is an audited configuration change — the caller resolves
    that flag and only calls this when it is on.
    """
    from apps.common.errors import SeparationOfDutiesViolation

    p = principal or current_principal()
    if drafted_by_id and p.actor_id and str(drafted_by_id) == str(p.actor_id):
        raise SeparationOfDutiesViolation(
            "The user who drafted this takedown cannot also approve it. A "
            "second approver must review it.",
            detail={"draftedBy": str(drafted_by_id)},
        )
