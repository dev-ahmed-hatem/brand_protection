"""Catalogue data a deployment needs before it can accept its first tenant.

Separated from ``seed_demo`` because the two kinds of seed data are not the
same kind of thing, and conflating them is how a production deployment ends up
with a fictional registrar in its playbook list.

**What is here** is contractual: the package tiers from SOW §5, with their
limits held as data (FR-QTA-01) so a tier can be re-scoped without a code
change. ``create_tenant`` refuses a tier that has no ``Package`` row, so
nothing can be onboarded until this is installed.

**What is deliberately not here** is everything invented for the demonstration:
the four tenants, the operator and client accounts, the six provider playbooks
with their observed removal rates. Those name providers that do not exist and
record outcomes that were never measured. A real deployment's playbooks are
written by its operator against providers it actually submits to, in
``console/admin/playbooks``.

``seed_demo`` imports from here so the demonstration and a real deployment
agree about what a Pro tier is.
"""

from __future__ import annotations

from typing import Any

#: SOW §5 / Specification §6.1. Limits are data, not code.
#:
#: ``roadmap_features`` carries RISK-04: three capabilities the package table
#: advertises to Pro and Enterprise that this engagement does not deliver. Held
#: as data so the admin console can show a package honestly rather than listing
#: a feature that silently does nothing.
PACKAGES: list[dict[str, Any]] = [
    {
        "tier": "basic",
        "name": "Basic",
        "name_ar": "الأساسية",
        "limits": {"domains": "5", "handles": "5", "takedowns": "10", "interval": "daily"},
        "roadmap": [],
    },
    {
        "tier": "pro",
        "name": "Pro",
        "name_ar": "المتقدمة",
        "limits": {
            "domains": "25", "handles": "20", "takedowns": "50", "interval": "every_6h",
        },
        "roadmap": ["Dark web and paste-site monitoring", "App store monitoring",
                    "On-premise deployment"],
    },
    {
        "tier": "enterprise",
        "name": "Enterprise",
        "name_ar": "المؤسسية",
        "limits": {
            "domains": "100", "handles": "100", "takedowns": "unlimited",
            "interval": "hourly",
        },
        "roadmap": ["Dark web and paste-site monitoring", "App store monitoring",
                    "On-premise deployment"],
    },
]

#: The tier a self-service registration is placed on.
#:
#: The smallest one, deliberately. A registrant has agreed to nothing and paid
#: nothing; the cadence and the asset count they get are the ones the platform
#: can afford to give away, and an operator raises them when there is a
#: contract behind the account (FR-QTA-02 overrides, audited).
SELF_SERVICE_TIER = "basic"

#: The four mailboxes the platform sends from, by purpose.
#:
#: Addresses are not here — they are per-deployment and come from the
#: environment. The *purposes* are fixed, because the code asks for a mailbox
#: by purpose (``apps.comms.services._mailbox``) and silently sends nothing
#: when one is missing.
MAILBOX_PURPOSES: list[tuple[str, str, str]] = [
    ("takedown", "MAIL_TAKEDOWN_ADDRESS", "Takedown submissions"),
    ("escalation", "MAIL_ESCALATION_ADDRESS", "Escalation notices"),
    ("reports", "MAIL_REPORTS_ADDRESS", "Report delivery"),
    ("general", "MAIL_GENERAL_ADDRESS", "General operations"),
]


def install_packages() -> int:
    """Create or update the package tiers and their limits. Idempotent."""
    from apps.tenancy.models import Package, PackageLimit

    for spec in PACKAGES:
        package, _ = Package.objects.update_or_create(
            tier=spec["tier"],
            defaults={
                "name": spec["name"],
                "name_ar": spec["name_ar"],
                "roadmap_features": spec["roadmap"],
            },
        )
        for name, value in spec["limits"].items():
            PackageLimit.objects.update_or_create(
                package=package, limit_name=name, defaults={"limit_value": value}
            )

    return len(PACKAGES)


def install_catalogues() -> dict[str, int]:
    """Scoring rules, connector registry and prompt templates. Idempotent."""
    from apps.agents.services import ensure_prompt_templates
    from apps.integrations.services import seed_integrations
    from apps.scoring.services import seed_scoring_rules

    return {
        "scoringRules": seed_scoring_rules(),
        "integrations": seed_integrations(),
        "promptTemplates": ensure_prompt_templates(),
    }
