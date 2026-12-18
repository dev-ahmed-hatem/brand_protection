"""The backend vocabulary against the frontend's TypeScript unions.

``frontend/src/lib/types.ts`` says of itself: "These mirror the System
Specification so that the mock data layer and the eventual /api/v1/ contracts
agree on shape and vocabulary. Where the spec names a state machine, the union
here is exhaustive."

Two copies of a vocabulary drift. This test is what stops that: it parses the
TypeScript and compares it to ``apps.common.enums``, so adding a case state on
one side and not the other fails here rather than as a blank cell on a screen
or an unhandled value in a filter.

The test parses with regular expressions rather than a TypeScript parser,
which is adequate because the file is machine-generated-looking by convention
and the patterns are anchored to the exact declarations. If a declaration is
reworded so a pattern stops matching, the test fails loudly as "union not
found" rather than silently passing — which is the important property.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from apps.common import enums

TYPES_TS = (
    Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "types.ts"
)

pytestmark = pytest.mark.skipif(
    not TYPES_TS.exists(),
    reason="frontend/src/lib/types.ts is not present in this checkout",
)


def _source() -> str:
    return TYPES_TS.read_text(encoding="utf-8")


def _union(name: str) -> list[str]:
    """The string members of ``export type <name> = "a" | "b" | …``."""
    match = re.search(
        rf"export type {re.escape(name)}\s*=\s*(?P<body>[^;]+);", _source()
    )
    assert match, f"union {name} not found in types.ts"
    return re.findall(r'"([^"]+)"', match.group("body"))


def _array(name: str) -> list[str]:
    """The members of ``export const <name>: T[] = [ "a", "b", … ]``."""
    match = re.search(
        rf"export const {re.escape(name)}(?::[^=]+)?=\s*\[(?P<body>[^\]]+)\]",
        _source(),
    )
    assert match, f"array {name} not found in types.ts"
    return re.findall(r'"([^"]+)"', match.group("body"))


def _literal_field(interface: str, field: str) -> list[str]:
    """The literal union of one field inside one interface."""
    block = re.search(
        rf"export interface {re.escape(interface)}\s*\{{(?P<body>.*?)\n\}}",
        _source(),
        re.DOTALL,
    )
    assert block, f"interface {interface} not found in types.ts"

    match = re.search(
        rf"\n\s+{re.escape(field)}\??:\s*(?P<v>(?:[^;]|\n)*?);", block.group("body")
    )
    assert match, f"field {field} not found on {interface}"
    return re.findall(r'"([^"]+)"', match.group("v"))


# ── Unions where order does not matter ────────────────────────────────────


@pytest.mark.parametrize(
    ("ts_name", "backend_values"),
    [
        ("Severity", enums.Severity.values),
        ("CaseState", enums.CaseState.values),
        ("AbuseType", enums.AbuseType.values),
        ("HostingState", enums.HostingState.values),
        ("DetectionSource", enums.DetectionSource.values),
        ("AssetType", enums.AssetType.values),
        ("Cadence", enums.Cadence.values),
        ("PackageTier", enums.PackageTier.values),
        ("TenantLifecycle", enums.TenantLifecycle.values),
        ("Milestone", enums.Milestone.values),
        ("Platform", enums.Platform.values),
        ("ApiScope", enums.ApiScope.values),
        ("WebhookEvent", enums.WebhookEvent.values),
    ],
)
def test_union_matches_the_backend_enum(ts_name, backend_values):
    assert set(_union(ts_name)) == set(backend_values), (
        f"{ts_name} in frontend/src/lib/types.ts and the matching enum in "
        f"apps/common/enums.py have drifted. Frontend only: "
        f"{sorted(set(_union(ts_name)) - set(backend_values))}; backend only: "
        f"{sorted(set(backend_values) - set(_union(ts_name)))}."
    )


def test_roles_match_apart_from_the_machine_identity():
    """The frontend Role union omits ``api_service``, correctly.

    §3.2 lists it as "Machine identity for API/webhook integration, scoped to
    one Tenant" — not a role a person holds and not one the console renders
    in a role picker. An API key's reach is its scope list rather than a
    position in the permission matrix, so the frontend has no use for the
    value and including it would offer it in a user-invite dropdown.

    Asserted as a named difference rather than left out of the drift check,
    so adding a *seventh* human role without telling the frontend still
    fails here.
    """
    frontend = set(_union("Role"))
    backend = set(enums.Role.values)

    assert frontend <= backend
    assert backend - frontend == {enums.Role.API_SERVICE}


# ── Ordered lists, where the order *is* the contract ──────────────────────


def test_severity_order_matches_exactly_including_order():
    """SEVERITY_ORDER is the sort order the case list uses.

    Critical-first, not alphabetical, and the two sides must agree or the
    console and the API sort differently.
    """
    assert _array("SEVERITY_ORDER") == list(enums.SEVERITY_ORDER)


def test_open_states_match_exactly():
    """OPEN_STATES decides what counts as open work on both sides."""
    assert set(_array("OPEN_STATES")) == set(enums.OPEN_STATES)


def test_api_scopes_array_matches_its_own_union():
    assert set(_array("API_SCOPES")) == set(enums.ApiScope.values)


def test_webhook_events_array_matches_its_own_union():
    assert set(_array("WEBHOOK_EVENTS")) == set(enums.WebhookEvent.values)


# ── Literal unions declared inline on interfaces ──────────────────────────


def test_evidence_kinds_match():
    assert set(_literal_field("EvidenceObject", "kind")) == set(
        enums.EvidenceKind.values
    )


def test_takedown_states_match():
    assert set(_literal_field("TakedownDraft", "state")) == set(
        enums.TakedownState.values
    )


def test_takedown_channels_match():
    assert set(_literal_field("TakedownDraft", "channel")) == set(
        enums.TakedownChannel.values
    )


def test_playbook_kinds_match():
    assert set(_literal_field("ProviderPlaybook", "kind")) == set(
        enums.PlaybookKind.values
    )


def test_agent_kinds_cover_the_frontend_set():
    """The frontend's AgentRun.kind omits the search assistant.

    That is correct and not drift: a search invocation is not a run attached
    to a case, so it never appears in a case's agent-run list. The backend
    therefore has one extra member, and the assertion is containment rather
    than equality.
    """
    frontend = set(_literal_field("AgentRun", "kind"))
    backend = set(enums.AgentKind.values)

    assert frontend <= backend
    assert backend - frontend == {enums.AgentKind.SEARCH}


def test_audit_categories_match():
    assert set(_literal_field("AuditEntry", "category")) == set(
        enums.AuditCategory.values
    )


def test_audit_decisions_match():
    assert set(_literal_field("AuditEntry", "decision")) == set(
        enums.AuditDecision.values
    )


def test_timeout_policies_match():
    assert set(_literal_field("Tenant", "timeoutPolicy")) == set(
        enums.TimeoutPolicy.values
    )


def test_escalation_timeout_policy_matches_on_the_escalation_type():
    assert set(_literal_field("Escalation", "policy")) == set(
        enums.TimeoutPolicy.values
    )


def test_actor_kinds_match():
    assert set(_literal_field("CaseEvent", "actorKind")) == set(enums.ActorKind.values)


def test_comment_visibility_matches():
    from apps.cases.models import CaseComment

    assert set(_literal_field("CaseComment", "visibility")) == set(
        CaseComment.Visibility.values
    )


def test_report_modes_match():
    assert set(_literal_field("ReportInstance", "mode")) == set(
        enums.ReportMode.values
    )


def test_discovered_asset_classifications_match():
    from apps.assets.models import DiscoveredAsset

    assert set(_literal_field("DiscoveredAsset", "classification")) == set(
        DiscoveredAsset.Classification.values
    )


def test_quota_limit_keys_match():
    from apps.tenancy.models import LimitName

    assert set(_literal_field("QuotaLimit", "key")) == set(LimitName.values)


def test_user_statuses_match():
    from apps.accounts.models import UserStatus

    assert set(_literal_field("PlatformUser", "status")) == set(UserStatus.values)


def test_integration_statuses_match():
    from apps.integrations.models import Integration

    assert set(_literal_field("Integration", "status")) == set(
        Integration.Status.values
    )


def test_integration_categories_match():
    from apps.integrations.models import Integration

    assert set(_literal_field("Integration", "category")) == set(
        Integration.Category.values
    )


def test_webhook_endpoint_statuses_match():
    from apps.integrations.models import WebhookEndpoint

    assert set(_literal_field("WebhookEndpoint", "status")) == set(
        WebhookEndpoint.Status.values
    )


def test_export_job_statuses_match():
    from apps.reporting.models import ExportJob

    assert set(_literal_field("ExportJob", "status")) == set(ExportJob.Status.values)


def test_scan_run_statuses_match():
    from apps.detection.models import ScanRun

    assert set(_literal_field("ScanRun", "status")) == set(ScanRun.Status.values)


def test_scan_run_triggers_match():
    from apps.detection.models import ScanRun

    assert set(_literal_field("ScanRun", "trigger")) == set(ScanRun.Trigger.values)


def test_cc_list_report_types_match():
    from apps.comms.models import CcList

    assert set(_literal_field("CcList", "reportType")) == set(
        CcList.ReportType.values
    )


def test_notification_kinds_match():
    from apps.comms.models import Notification

    assert set(_literal_field("Notification", "kind")) == set(
        Notification.Kind.values
    )


# ── The vocabulary endpoint ───────────────────────────────────────────────


@pytest.mark.django_db
def test_the_vocabulary_endpoint_serves_the_same_values():
    """A filter dropdown must not be able to offer a value the server rejects.

    The endpoint is what the console populates its filters from, so it is
    checked against the same enums rather than hand-listed.
    """
    from django.test import RequestFactory

    from apps.tenancy.api import vocabulary

    served = vocabulary(RequestFactory().get("/"))

    assert served["severities"] == list(enums.SEVERITY_ORDER)
    assert set(served["caseStates"]) == set(enums.CaseState.values)
    assert set(served["abuseTypes"]) == set(enums.AbuseType.values)
    assert set(served["roles"]) == set(enums.Role.values)
    assert set(served["webhookEvents"]) == set(enums.WebhookEvent.values)
    assert set(served["apiScopes"]) == set(enums.ApiScope.values)


def test_severity_rank_is_consistent_with_the_order():
    assert enums.SEVERITY_RANK[enums.Severity.CRITICAL] == 0
    assert enums.SEVERITY_RANK[enums.Severity.INFORMATIONAL] == 4
    assert len(enums.SEVERITY_RANK) == len(enums.SEVERITY_ORDER)


def test_open_and_terminal_states_partition_the_machine():
    """Every case state is either open work or terminal.

    A state in neither list would be invisible to the dashboard counts and to
    the review queue at once.
    """
    covered = set(enums.OPEN_STATES) | set(enums.TERMINAL_STATES)
    assert covered == set(enums.CaseState.values)
    assert not set(enums.OPEN_STATES) & set(enums.TERMINAL_STATES)


def test_cadence_minutes_covers_every_cadence():
    assert set(enums.CADENCE_MINUTES) == set(enums.Cadence.values)
    # And is strictly increasing in the order the enum declares.
    minutes = [enums.CADENCE_MINUTES[c] for c in enums.Cadence.values]
    assert minutes == sorted(minutes)
