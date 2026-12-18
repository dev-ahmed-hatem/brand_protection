"""Run one detection pass for one tenant, synchronously, from a terminal.

There was no way to do this. The three routes that existed each carry a
condition that makes them wrong for a rehearsal:

* ``POST /detection/scans`` needs a signed-in operator with ``asset.configure``
  and runs inside a web request — so a pass long enough to be interesting is a
  pass long enough to look like a hung browser.
* ``run_due_jobs --job detection.dispatch_due_scans --force`` scans *every*
  tenant whose cadence is due, which is the opposite of what you want when you
  are looking at one brand.
* ``seed_demo`` scans, but only after rebuilding a fictional demonstration
  around it.

So: one tenant, one cap, one line, and a summary that says what the funnel did
rather than only how many findings came out of it. The rejection counts are the
interesting half — "2,814 of 3,000 permutations are not registered" is the
number that explains what the platform is for.

**It refuses to be quietly synthetic.** A rehearsal against the mock adapters
produces a plausible result set naming real brands, which is exactly the failure
this command exists to prevent, so the provider is named on every run and
``--require-live`` turns the warning into a refusal.
"""

from __future__ import annotations

import time
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from adapters.base import capture_provider, feed_provider
from apps.common.context import system_context, tenant_context
from apps.common.enums import DetectionSource
from apps.detection.models import ScanRun
from apps.detection.tasks import exclusive


class Command(BaseCommand):
    help = "Run one scan pass for one tenant, in this process, and report the funnel."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--tenant",
            default="",
            help=(
                "Short name, display name or id. Omit (or pass an unknown "
                "value) to list the tenants that can be scanned."
            ),
        )
        parser.add_argument(
            "--cap",
            type=int,
            default=None,
            help=(
                "Permutations per asset. Defaults to settings.PERMUTATION_CAP. "
                "Every permutation costs one RDAP lookup against a real "
                "registry, budgeted at RDAP_BUDGET_PER_MINUTE per registry per "
                "minute, so a cap of 200 is about three minutes and 3,000 is "
                "about fifty."
            ),
        )
        parser.add_argument(
            "--source",
            default=DetectionSource.MANUAL,
            choices=[choice for choice, _ in DetectionSource.choices],
            help="Recorded on the run and on anything it raises.",
        )
        parser.add_argument(
            "--asset",
            action="append",
            default=[],
            dest="assets",
            help=(
                "Limit the pass to assets whose value or label matches. "
                "Repeatable. Without it, every active scannable asset is swept."
            ),
        )
        parser.add_argument(
            "--social",
            action="store_true",
            help=(
                "Sweep the social platforms, app stores and marketplaces "
                "instead of the domain namespace. Different assets, different "
                "adapter, different lock."
            ),
        )
        parser.add_argument(
            "--platform",
            action="append",
            default=[],
            dest="platforms",
            help=(
                "With --social, restrict the pass to these platforms. "
                "Repeatable. Without it, every platform this deployment can "
                "actually reach is swept."
            ),
        )
        parser.add_argument(
            "--require-live",
            action="store_true",
            help="Refuse to run against a mock adapter rather than warning.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        from apps.tenancy.models import Tenant

        social = options["social"]

        with system_context("manual scan from the command line"):
            tenant = self._resolve(Tenant, options["tenant"])
            self._report_providers(require_live=options["require_live"], social=social)

            asset_ids = self._select_assets(tenant, options["assets"])

            # Separate locks on purpose. The two passes touch entirely
            # different external services, so a fifty-minute registry sweep has
            # no business suppressing a social one.
            lock = f"social:{tenant.pk}" if social else f"scan:{tenant.pk}"
            with tenant_context(str(tenant.pk)), exclusive(lock) as held:
                if not held:
                    kind = "social scan" if social else "scan"
                    raise CommandError(
                        f"A {kind} is already running for {tenant.short_name}. "
                        "Two passes at once count one detection twice on every "
                        "case both of them see."
                    )
                if social:
                    self._run_social(tenant, asset_ids=asset_ids, options=options)
                else:
                    self._run(tenant, asset_ids=asset_ids, options=options)

    # -- Resolution --------------------------------------------------------

    def _resolve(self, model: Any, given: str) -> Any:
        """One tenant, or a listing explaining what the choices are."""
        if given:
            lookup = Q(short_name__iexact=given) | Q(name__iexact=given)
            if len(given) >= 32:
                lookup |= Q(pk__iexact=given)
            matches = list(model.objects.filter(lookup)[:5])
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                names = ", ".join(t.short_name for t in matches)
                raise CommandError(f"{given!r} matches more than one tenant: {names}")

        self.stdout.write(self.style.WARNING("Name a tenant with --tenant. These exist:\n"))
        rows = list(model.objects.order_by("short_name"))
        if not rows:
            raise CommandError(
                "There are no tenants at all. Register one at /en/register, or "
                "run seed_platform first so that a package tier exists to "
                "register into."
            )
        for row in rows:
            mark = " " if row.is_scanning else "!"
            tier = row.package.tier if row.package_id else "-"
            self.stdout.write(
                f"  {mark} {row.short_name:<24} {row.lifecycle:<12} {tier:<12} {row.name}"
            )
        self.stdout.write(
            "\n  An exclamation mark is a tenant that is not scanned: scanning "
            "stops at suspended and beyond (FR-TEN-05)."
        )
        raise CommandError("No tenant selected.")

    def _select_assets(self, tenant: Any, patterns: list[str]) -> list[str] | None:
        """Asset ids for ``--asset``, or None for everything scannable."""
        if not patterns:
            return None

        from apps.assets.models import Asset

        lookup = Q()
        for pattern in patterns:
            lookup |= Q(normalised_value__icontains=pattern) | Q(label__icontains=pattern)

        ids = list(
            Asset.objects.for_tenant(str(tenant.pk))
            .filter(lookup, is_active=True)
            .values_list("pk", flat=True)
        )
        if not ids:
            joined = ", ".join(patterns)
            raise CommandError(
                f"No active asset of {tenant.short_name} matches {joined}. "
                "Scanning nothing would still record a run that succeeded, "
                "which is the worst available answer."
            )
        return [str(pk) for pk in ids]

    # -- Reporting ---------------------------------------------------------

    def _report_providers(self, *, require_live: bool, social: bool = False) -> None:
        from adapters.base import social_provider

        capture = capture_provider()
        collector = social_provider() if social else feed_provider()
        synthetic = [a.name for a in (collector, capture) if a.synthetic]

        label = "social " if social else "feeds  "
        self.stdout.write(f"  {label} {collector.name}")
        self.stdout.write(f"  capture {capture.name}\n")

        if social:
            matrix = collector.capabilities()
            covered = sorted(p for p, e in matrix.items() if e.get("covered"))
            missing = sorted(
                {name for e in matrix.values() for name in e.get("missing", [])}
            )
            self.stdout.write(f"  reachable  {', '.join(covered) or 'nothing'}")
            if missing:
                self.stdout.write(
                    self.style.WARNING(f"  unset      {', '.join(missing)}")
                )
            self.stdout.write("")

        if not synthetic:
            return
        message = (
            f"Synthetic adapter in force: {', '.join(synthetic)}. Registrars, "
            "registration dates and screenshots will be fabricated — including "
            "plausible look-alikes of real brands. Set FEED_PROVIDER and "
            "CAPTURE_PROVIDER to the live classes in backend/.env."
        )
        if require_live:
            raise CommandError(message)
        self.stdout.write(self.style.WARNING(f"  ! {message}\n"))

    def _run(self, tenant: Any, *, asset_ids: list[str] | None, options: dict[str, Any]) -> None:
        from apps.detection.services import run_scan

        started = time.monotonic()
        self.stdout.write(f"Scanning {tenant.short_name} ({tenant.name})...")

        summary = run_scan(
            tenant,
            trigger=ScanRun.Trigger.MANUAL,
            source=options["source"],
            asset_ids=asset_ids,
            permutation_cap=options["cap"],
        )

        run = summary.run
        elapsed = time.monotonic() - started
        ok = run.status == ScanRun.Status.SUCCEEDED
        style = self.style.SUCCESS if ok else self.style.WARNING

        self.stdout.write("")
        self.stdout.write(style(f"  {run.status}  in {elapsed:,.0f}s  (run {run.pk})"))
        self.stdout.write(f"  assets      {run.assets_checked}")
        self.stdout.write(f"  candidates  {summary.candidates}")
        self.stdout.write(f"  raised      {summary.raised}")
        self.stdout.write(f"  updated     {summary.updated}")

        if summary.rejected:
            self.stdout.write("\n  Rejected, by reason:")
            for reason, count in sorted(summary.rejected.items(), key=lambda kv: -kv[1]):
                self.stdout.write(f"    {count:>6}  {reason}")

        if summary.errors:
            self.stdout.write(self.style.WARNING(f"\n  {len(summary.errors)} error(s):"))
            for error in summary.errors[:10]:
                self.stdout.write(f"    {error}")
            if len(summary.errors) > 10:
                self.stdout.write(f"    ... and {len(summary.errors) - 10} more")

    def _run_social(
        self, tenant: Any, *, asset_ids: list[str] | None, options: dict[str, Any]
    ) -> None:
        from apps.detection.social import run_social_scan

        started = time.monotonic()
        self.stdout.write(
            f"Sweeping platforms for {tenant.short_name} ({tenant.name})..."
        )

        summary = run_social_scan(
            tenant,
            trigger=ScanRun.Trigger.MANUAL,
            asset_ids=asset_ids,
            handle_cap=options["cap"],
            platforms=tuple(options["platforms"]),
        )

        run = summary.run
        elapsed = time.monotonic() - started
        ok = run.status == ScanRun.Status.SUCCEEDED
        style = self.style.SUCCESS if ok else self.style.WARNING

        self.stdout.write("")
        self.stdout.write(style(f"  {run.status}  in {elapsed:,.0f}s  (run {run.pk})"))
        self.stdout.write(f"  assets      {run.assets_checked}")
        self.stdout.write(f"  candidates  {summary.candidates}")
        self.stdout.write(f"  raised      {summary.raised}")
        self.stdout.write(f"  updated     {summary.updated}")

        if summary.rejected:
            self.stdout.write("\n  Rejected, by reason:")
            for reason, count in sorted(summary.rejected.items(), key=lambda kv: -kv[1]):
                self.stdout.write(f"    {count:>6}  {reason}")

        if summary.notes:
            self.stdout.write("\n  Per source:")
            for source, note in sorted(summary.notes.items()):
                self.stdout.write(f"    {source:<16} {note}")

        if summary.partial:
            self.stdout.write(
                self.style.WARNING(
                    "\n  Partial: at least one source could not be read, so this "
                    "is not a complete picture of the platforms."
                )
            )

        if summary.errors:
            self.stdout.write(
                self.style.WARNING(f"\n  {len(summary.errors)} error(s):")
            )
            for error in summary.errors[:10]:
                self.stdout.write(f"    {error}")
