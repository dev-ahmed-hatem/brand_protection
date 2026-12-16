"""Install what a fresh deployment needs before it can accept its first tenant.

Three catalogues and four mailboxes. Nothing invented, no demo tenants, no
accounts, and nothing that claims a measurement that was never taken — see
``apps.common.catalogues`` for the line between this and ``seed_demo``.

Why it is a command and not only ``POST /platform/seed-defaults``: that
endpoint installs the scoring rules, the connector registry and the prompt
templates, but not the package tiers — and ``create_tenant`` refuses a tier
with no ``Package`` row. So a freshly migrated deployment could be configured
through the API right up to the point of onboarding anybody, and then could
not. It also needs running before any user exists, which an authenticated
endpoint cannot serve.

Idempotent. Safe to re-run after an upgrade that adds a scoring rule or a
prompt template, which is the usual reason to.
"""

from __future__ import annotations

import os
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from apps.common.catalogues import MAILBOX_PURPOSES, install_catalogues, install_packages
from apps.common.context import system_context


class Command(BaseCommand):
    help = "Install package tiers, scoring rules, prompt templates and mailboxes."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--mail-domain",
            default="",
            help=(
                "Derive the four sending addresses from one domain, e.g. "
                "'example.com' gives takedowns@, alerts@, reports@ and ops@. "
                "Per-address environment variables override it."
            ),
        )
        parser.add_argument(
            "--transport",
            default="",
            help=(
                "Transport to record on the mailboxes: smtp, graph or mock. "
                "Defaults to smtp when MAIL_TRANSPORT names a live adapter and "
                "mock otherwise, so the two cannot disagree silently."
            ),
        )
        parser.add_argument(
            "--skip-mailboxes",
            action="store_true",
            help="Install the catalogues only. Use when mail is configured by hand.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        # A system principal, because this is internal code rather than a
        # person: the audit trail says so instead of attributing the install to
        # whoever happened to be at the shell.
        with system_context("platform seed"):
            tiers = install_packages()
            self.stdout.write(f"Packages: {tiers} tier(s), limits held as data")

            counts = install_catalogues()
            self.stdout.write(
                "Catalogues: "
                f"{counts['scoringRules']} scoring rule(s), "
                f"{counts['integrations']} connector(s), "
                f"{counts['promptTemplates']} prompt template(s)"
            )

            if not options["skip_mailboxes"]:
                self._mailboxes(options["mail_domain"], options["transport"])

        self.stdout.write(
            self.style.SUCCESS(
                "Platform catalogues installed. A tenant can now be onboarded."
            )
        )
        self.stdout.write(
            "Next: `manage.py createcachetable` if this deployment uses the "
            "database cache, then create the first operator account with "
            "`manage.py createsuperuser`."
        )

    def _mailboxes(self, mail_domain: str, transport: str) -> None:
        from django.conf import settings

        from apps.comms.models import Mailbox

        if not transport:
            # Derived rather than defaulted, so a deployment cannot end up with
            # mailboxes recorded as `smtp` while the adapter is the mock — the
            # health screen reads the mailbox row, and that disagreement is
            # exactly the kind a green dashboard hides.
            transport = "mock" if ".mock." in settings.MAIL_TRANSPORT else "smtp"

        local_parts = {
            "takedown": "takedowns",
            "escalation": "alerts",
            "reports": "reports",
            "general": "ops",
        }

        resolved: list[tuple[str, str, str]] = []
        for purpose, env_name, label in MAILBOX_PURPOSES:
            address = os.environ.get(env_name, "").strip()
            if not address and mail_domain:
                address = f"{local_parts[purpose]}@{mail_domain.lstrip('@')}"
            if not address:
                raise CommandError(
                    f"No address for the '{purpose}' mailbox. Set {env_name}, or "
                    f"pass --mail-domain to derive all four, or "
                    f"--skip-mailboxes to configure them another way. The code "
                    f"asks for a mailbox by purpose and sends nothing at all "
                    f"when one is missing, which is a silent failure."
                )
            resolved.append((purpose, address, label))

        for purpose, address, label in resolved:
            Mailbox.objects.update_or_create(
                address=address,
                defaults={
                    "label": label,
                    "purpose": purpose,
                    "transport": transport,
                    "is_active": True,
                },
            )

        from apps.comms.services import verify_mailboxes

        verify_mailboxes()
        self.stdout.write(
            f"Mailboxes: {len(resolved)} on transport '{transport}', "
            "SPF/DKIM/DMARC checked"
        )
