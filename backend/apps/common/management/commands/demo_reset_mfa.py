"""Clear an operator's second factor so it can be re-enrolled.

For a demonstration environment only, and for one situation: the TOTP secrets
``seed_demo`` printed are shown once, and once the terminal that printed them
is gone there is no way back into an operator account — MFA is mandatory for
every operator (NFR-SEC-04) and the stored secret is not recoverable through
any product surface.

This removes the confirmed authenticator rather than revealing it. The next
sign-in then verifies the password, finds no second factor, and routes to the
enrolment screen with a fresh QR code — the same path a new member of staff
walks on their first day. Nothing is bypassed: the account still cannot reach
the console until an authenticator is enrolled and a code from it verifies.

Unused recovery codes go with the device. A code minted against the old secret
would otherwise survive as a working bypass of the new one.

    python manage.py demo_reset_mfa l.alharbi@sentinel-mssp.example
    python manage.py demo_reset_mfa --all-operators
"""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.common.context import system_context


class Command(BaseCommand):
    help = "Clear an operator's authenticator so it can be re-enrolled at next sign-in."

    def add_arguments(self, parser) -> None:  # type: ignore[no-untyped-def]
        parser.add_argument(
            "email",
            nargs="?",
            help="The operator account to clear. Omit with --all-operators.",
        )
        parser.add_argument(
            "--all-operators",
            action="store_true",
            help="Clear every operator account rather than one named address.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        from apps.accounts.models import User

        email = options["email"]
        every = options["all_operators"]

        if bool(email) == bool(every):
            raise CommandError("Give an email address, or --all-operators, but not both.")

        # Written as a system action: this is internal tooling, and the audit
        # trail should say so rather than attribute it to whoever is about to
        # sign in.
        with system_context("demo mfa reset"):
            users = (
                User.objects.filter(scope="operator")
                if every
                else User.objects.filter(email=str(email).strip().lower())
            )
            targets = list(users)

            if not targets:
                raise CommandError(
                    f"No such account: {email}" if email else "No operator accounts found."
                )

            for user in targets:
                with transaction.atomic():
                    devices = user.mfa_devices.count()
                    codes = user.recovery_codes.filter(used_at__isnull=True).count()
                    user.mfa_devices.all().delete()
                    user.recovery_codes.all().delete()
                    user.mfa_enrolled = False
                    user.save(update_fields=["mfa_enrolled", "updated_at"])

                self.stdout.write(
                    f"  {user.email:36s} cleared {devices} device(s), {codes} unused code(s)"
                )

        self.stdout.write("")
        self.stdout.write(
            self.style.SUCCESS(
                f"{len(targets)} account(s) reset. Sign in with the password as usual; "
                "the enrolment screen will show a QR code to scan."
            )
        )
