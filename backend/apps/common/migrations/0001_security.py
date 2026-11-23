"""Database-enforced tenant isolation and append-only audit tables.

Everything here is PostgreSQL-only and skips silently on SQLite (see
``PostgresOnly`` in apps/common/db.py), so the migration history is identical
on both engines and the development database is a faithful rehearsal of
production in every respect except the two the engine cannot provide.

Those two absences are the reason this migration is a single list rather than
a policy scattered across each app's own migrations: the set of tables under
row-level security is a security boundary, and a boundary defined in twelve
places is one nobody can audit. ``tests/test_isolation.py`` asserts that every
TenantScopedModel subclass appears in ``TENANT_TABLES`` below, so adding a
model without protecting it fails the suite rather than shipping quietly.
"""

from __future__ import annotations

from django.db import migrations

from apps.common.db import enable_extensions, enable_rls, enforce_append_only

#: Every table carrying a tenant_id. Kept as literal names rather than derived
#: from the app registry because a migration must describe the schema at this
#: point in history, not whatever the models happen to say today.
TENANT_TABLES = [
    # assets
    "assets_asset",
    "assets_allowlistentry",
    "assets_suppression",
    "assets_brandasset",
    "assets_executive",
    "assets_discoveredasset",
    # detection
    "detection_scanrun",
    "detection_candidate",
    "detection_finding",
    # evidence
    "evidence_evidenceobject",
    # scoring
    "scoring_scorefactor",
    "scoring_severityoverride",
    # cases
    "cases_campaign",
    "cases_case",
    "cases_caseevent",
    "cases_casecomment",
    "cases_caserelation",
    # agents
    "agents_agentinvocation",
    "agents_agentclaim",
    # escalation
    "escalation_escalationcontact",
    "escalation_escalation",
    "escalation_escalationdecision",
    "escalation_decisionlink",
    # takedown
    "takedown_takedown",
    "takedown_takedownevent",
    # reporting
    "reporting_reportinstance",
    "reporting_reportartifact",
    "reporting_exportjob",
    # comms
    "comms_message",
    "comms_notification",
    "comms_cclist",
    # integrations
    "integrations_apikey",
    "integrations_webhookendpoint",
    "integrations_webhookdelivery",
    "integrations_ceftarget",
]

#: Tables that may be inserted into but never updated or deleted.
#:
#: ``audit_auditevent`` is the one FR-AUD-02 names explicitly. The other three
#: are the per-object histories that the same argument applies to: a case
#: timeline, a takedown timeline and an escalation decision are all evidence
#: of who did what, and evidence that can be edited is not evidence.
APPEND_ONLY_TABLES = [
    "audit_auditevent",
    "cases_caseevent",
    "takedown_takedownevent",
    "escalation_escalationdecision",
]

#: ``audit_auditevent`` is deliberately *not* in TENANT_TABLES. Its tenant_id
#: is nullable — a failed sign-in and a platform setting change belong to no
#: tenant — and a policy comparing a nullable column to the session tenant
#: would hide exactly those rows from the only people entitled to read them.
#: Isolation for the audit trail is enforced in the query layer instead
#: (apps/audit/queries.py), which filters on both tenant and role.


class Migration(migrations.Migration):
    """Runs last: it needs every table it protects to exist."""

    initial = False

    dependencies = [
        ("accounts", "0001_initial"),
        ("agents", "0001_initial"),
        ("assets", "0001_initial"),
        ("audit", "0001_initial"),
        ("cases", "0001_initial"),
        ("comms", "0001_initial"),
        ("detection", "0001_initial"),
        ("escalation", "0001_initial"),
        ("evidence", "0001_initial"),
        ("integrations", "0001_initial"),
        ("reporting", "0001_initial"),
        ("scoring", "0001_initial"),
        ("takedown", "0001_initial"),
        ("tenancy", "0001_initial"),
    ]

    operations = [
        # pg_trgm for fuzzy domain matching, pgvector for CLIP embeddings
        # (ADR-003). Both are extensions rather than separate services, which
        # is the single-stack constraint ADR-002 imposes.
        *enable_extensions("pg_trgm", "vector"),
        *enable_rls(*TENANT_TABLES),
        *enforce_append_only(*APPEND_ONLY_TABLES),
    ]
