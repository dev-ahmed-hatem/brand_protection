"""Seed a working demonstration environment.

This command does **not** insert pre-made rows for cases, findings, evidence
or audit records. It configures tenants, assets and playbooks, and then runs
the real pipeline — scan, enrich, capture, score, open case, store evidence,
request agent triage, draft, approve, submit, poll replies, generate reports —
through the mock adapters.

That distinction is the whole point. Hand-written fixture rows would have
unverifiable hash chains, score factors that do not add up to their score,
audit entries with no predecessor, and takedowns that never passed a
four-eyes check. Everything this command produces is internally consistent
because it was produced the same way production will produce it, and the
integrity sweep passes on it.

The identities, tenants and playbooks are the ones the frontend fixtures
already use, so the demo keeps its exact copy, its Arabic, and the four-eyes
story that the case screens are written around.
"""

from __future__ import annotations

from contextlib import suppress
from datetime import date
from typing import Any

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.common.context import Principal, system_context, tenant_context, use_principal
from apps.common.errors import Conflict, ValidationFailed

# ── Fixture data, carried over from frontend/src/lib/mock ─────────────────

OPERATOR = {
    "name": "Sentinel",
    "reports": "reports@sentinel-mssp.example",
    "takedowns": "takedowns@sentinel-mssp.example",
    "alerts": "alerts@sentinel-mssp.example",
    "general": "ops@sentinel-mssp.example",
}

#: §6.1. Stored as data (FR-QTA-01) — no limits in code beyond this seed.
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
        # RISK-04: advertised, not delivered in this engagement. Held as data
        # so the admin console can show a package honestly.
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

TENANTS: list[dict[str, Any]] = [
    {
        "short_name": "Al-Noor", "name": "Bank Al-Noor", "name_ar": "بنك النور",
        "sector": "Retail and corporate banking",
        "sector_ar": "الخدمات المصرفية للأفراد والشركات",
        "tier": "enterprise", "lifecycle": "active", "mark": "AN",
        "accent": "#1c5fa8", "cadence": "hourly", "hold_minutes": 30,
        "locale": "ar", "seed_expires": date(2027, 9, 30),
        "domains": ["alnoor.com.sa", "alnoorbank.com"],
        "brand_terms": ["alnoor", "bankalnoor"],
        "handles": ["banknoor", "alnoor_sa"],
    },
    {
        "short_name": "Tahweel", "name": "Tahweel Pay", "name_ar": "تحويل باي",
        "sector": "Payments and remittance", "sector_ar": "المدفوعات والحوالات",
        "tier": "pro", "lifecycle": "active", "mark": "TP",
        "accent": "#1f6b33", "cadence": "every_6h", "hold_minutes": 30,
        "locale": "en", "seed_expires": date(2027, 3, 14),
        "domains": ["tahweelpay.com"],
        "brand_terms": ["tahweel", "tahweelpay"],
        "handles": ["tahweelpay"],
    },
    {
        "short_name": "Al-Masar", "name": "Al-Masar Insurance", "name_ar": "تأمين المسار",
        "sector": "General and health insurance", "sector_ar": "التأمين العام والصحي",
        "tier": "pro", "lifecycle": "active", "mark": "MI",
        "accent": "#8a5a1f", "cadence": "every_6h", "hold_minutes": 45,
        "locale": "ar", "seed_expires": date(2026, 12, 31),
        "domains": ["almasar-insurance.com.sa"],
        "brand_terms": ["almasar"],
        "handles": ["almasar_care"],
    },
    {
        "short_name": "Saafi", "name": "Saafi Capital", "name_ar": "صافي كابيتال",
        "sector": "Asset management", "sector_ar": "إدارة الأصول",
        "tier": "basic", "lifecycle": "onboarding", "mark": "SC",
        "accent": "#6b4f8a", "cadence": "daily", "hold_minutes": 30,
        "locale": "en", "seed_expires": None,
        "domains": ["saafi-capital.com"],
        "brand_terms": ["saafi"],
        "handles": [],
    },
]

#: The signed-in operator is Layla (an approver) and the signed-in portal user
#: is Hessa (a client_admin) — the same two identities the frontend fixtures
#: use, so the four-eyes story on the case screens is about one person.
OPERATOR_USERS: list[dict[str, Any]] = [
    ("Layla Al-Harbi", "ليلى الحربي", "l.alharbi@sentinel-mssp.example", "approver", "en"),
    ("Omar Siddiqui", "عمر صدّيقي", "o.siddiqui@sentinel-mssp.example", "analyst", "en"),
    ("Noura Al-Qahtani", "نورة القحطاني", "n.alqahtani@sentinel-mssp.example", "analyst", "ar"),
    ("Faisal Al-Dosari", "فيصل الدوسري", "f.aldosari@sentinel-mssp.example", "approver", "en"),
    ("Maha Al-Shehri", "مها الشهري", "m.alshehri@sentinel-mssp.example", "operator_admin", "ar"),
    ("Tariq Benali", "طارق بن علي", "t.benali@sentinel-mssp.example", "super_admin", "en"),
]

TENANT_USERS: list[tuple[str, str, str, str, str, str, str]] = [
    ("Hessa Al-Mutairi", "حصة المطيري", "h.almutairi@alnoor.example",
     "client_admin", "Al-Noor", "active", "ar"),
    ("Yousef Al-Amri", "يوسف العامري", "y.alamri@alnoor.example",
     "client_viewer", "Al-Noor", "active", "ar"),
    ("Reem Al-Fahad", "ريم الفهد", "r.alfahad@alnoor.example",
     "client_viewer", "Al-Noor", "invited", "en"),
    ("Badr Al-Juhani", "بدر الجهني", "b.aljuhani@tahweel.example",
     "client_admin", "Tahweel", "active", "en"),
    ("Abeer Al-Zahrani", "عبير الزهراني", "a.alzahrani@almasar.example",
     "client_admin", "Al-Masar", "active", "ar"),
    ("Saud Al-Ghamdi", "سعود الغامدي", "s.alghamdi@saafi.example",
     "client_admin", "Saafi", "invited", "en"),
]

PLAYBOOKS: list[dict[str, Any]] = [
    {
        "provider": "Budget registrar (abuse desk)",
        "provider_ar": "مُسجِّل اقتصادي (مكتب الإساءة)",
        "kind": "registrar", "channel": "email",
        "destination": "abuse@registrar-a.example",
        "applies_to": ["phishing", "cloned_login", "typosquat", "homoglyph", "combosquat"],
        "escalate_after_days": 3,
        "escalation_path": "Registry abuse contact, then ICANN compliance form.",
        "escalation_path_ar": "جهة الإساءة في السجل، ثم نموذج الالتزام في ICANN.",
        "requires_brand_seed": True, "language": "en",
        "policy_citation": "Registration agreement, abusive-use clause",
        "outcome": (64, 51, 41.0),
    },
    {
        "provider": "National registry (.sa)",
        "provider_ar": "السجل الوطني (.sa)",
        "kind": "registry", "channel": "web_form_manual",
        "destination": "Registry abuse portal — manual submission with case pack",
        "applies_to": ["phishing", "cloned_login", "homoglyph"],
        "escalate_after_days": 2,
        "escalation_path": "Direct registry liaison, then the sector regulator.",
        "escalation_path_ar": "التواصل المباشر مع السجل، ثم الجهة التنظيمية للقطاع.",
        "requires_brand_seed": True, "language": "ar",
        "policy_citation": "National domain registration policy",
        "outcome": (11, 10, 19.0),
    },
    {
        "provider": "EU hosting provider",
        "provider_ar": "مزوّد استضافة أوروبي",
        "kind": "hosting", "channel": "email",
        "destination": "abuse@hosting-b.example",
        "applies_to": ["phishing", "cloned_login", "job_fraud", "parked"],
        "escalate_after_days": 4,
        "escalation_path": "Upstream transit provider, then the national CERT.",
        "escalation_path_ar": "مزوّد العبور الأعلى، ثم المركز الوطني للاستجابة.",
        "requires_brand_seed": True, "language": "en",
        "policy_citation": "Acceptable use policy, section on phishing",
        "outcome": (38, 33, 58.0),
    },
    {
        "provider": "Meta brand rights protection",
        "provider_ar": "حماية حقوق العلامة في Meta",
        "kind": "social", "channel": "api",
        "destination": "Meta IP reporting API — brand rights owner account",
        "applies_to": ["social_impersonation", "executive_impersonation"],
        "escalate_after_days": 5,
        "escalation_path": "Brand rights manager escalation queue.",
        "escalation_path_ar": "قائمة تصعيد مدير حقوق العلامة.",
        "requires_brand_seed": True, "language": "en",
        "policy_citation": "Community standards on impersonation",
        "outcome": (27, 21, 72.0),
    },
    {
        # High volume, low removal rate: the escalation path is the fix rather
        # than more submissions. Kept because the playbook screen is only
        # worth having if it can show one that is not working.
        "provider": "Offshore registrar (low responsiveness)",
        "provider_ar": "مُسجِّل خارجي (استجابة منخفضة)",
        "kind": "registrar", "channel": "email",
        "destination": "abuse@registrar-c.example",
        "applies_to": ["typosquat", "combosquat", "parked", "cert_anomaly"],
        "escalate_after_days": 2,
        "escalation_path": (
            "Escalate early — registry abuse contact at day 2, ICANN at day 5. "
            "Submissions alone rarely resolve here."
        ),
        "escalation_path_ar": (
            "صعّد مبكراً — جهة الإساءة في السجل في اليوم الثاني، وICANN في الخامس. "
            "الطلبات وحدها نادراً ما تُحلّ هنا."
        ),
        "requires_brand_seed": True, "language": "en",
        "policy_citation": "Registration agreement, abusive-use clause",
        "outcome": (31, 9, 186.0),
    },
    {
        "provider": "Global CDN abuse team",
        "provider_ar": "فريق الإساءة في شبكة توصيل عالمية",
        "kind": "cdn", "channel": "api",
        "destination": "CDN abuse API — verified reporter programme",
        "applies_to": ["phishing", "cloned_login"],
        "escalate_after_days": 1,
        "escalation_path": (
            "Origin host identified from the abuse response, then that host's "
            "abuse desk."
        ),
        "escalation_path_ar": "تحديد المُضيف الأصلي من رد الإساءة، ثم مكتب الإساءة لديه.",
        "requires_brand_seed": False, "language": "en",
        "policy_citation": "CDN terms of service, prohibited content",
        "outcome": (22, 20, 9.0),
    },
]

DEFAULT_PASSWORD = "DemoPassword!2026"


class Command(BaseCommand):
    help = "Seed a working demonstration environment by running the real pipeline."

    def add_arguments(self, parser) -> None:  # type: ignore[no-untyped-def]
        parser.add_argument(
            "--permutation-cap",
            type=int,
            default=140,
            help=(
                "Permutations per asset. Lower than the production default of "
                "3000 so a seed finishes in seconds; the priority ordering "
                "means the cap keeps the likeliest candidates."
            ),
        )
        parser.add_argument(
            "--password",
            default=DEFAULT_PASSWORD,
            help="Password for every seeded account.",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete all tenants (and their data) before seeding.",
        )
        parser.add_argument(
            "--quiet-agents",
            action="store_true",
            help=(
                "Skip agent enrichment, to seed with the model gateway "
                "effectively absent (demonstrates FR-AI-10 / AC-M2-09)."
            ),
        )

    def handle(self, *args: Any, **options: Any) -> None:
        cap = options["permutation_cap"]
        password = options["password"]

        #: Collected as the accounts are enrolled and printed at the end. They
        #: are held on the command rather than on the user objects, because
        #: the summary re-queries and would get fresh instances without them.
        #:
        #: Empty in this phase: sign-in is email and password only, so there
        #: is nothing to enrol and nothing to print. See ``_enrol_mfa``.
        self.totp_secrets: dict[str, str] = {}
        self.api_key_secret = ""
        self.webhook_secret = ""

        if options["reset"]:
            self._reset()

        # Everything runs as a system principal: it is internal code, not a
        # person, and the audit trail says so rather than attributing the
        # seed to somebody who was not there.
        with system_context("demo seed"):
            self._catalogues()
            packages = self._packages()
            users = self._users(password)
            self._mailboxes()
            playbooks = self._playbooks(users)

            tenants = []
            for spec in TENANTS:
                tenant = self._tenant(spec, packages, users)
                tenants.append((tenant, spec))

            if options["quiet_agents"]:
                self.stdout.write(
                    self.style.WARNING(
                        "Seeding with agent enrichment disabled: cases will be "
                        "flagged as lacking agent enrichment (FR-AI-10)."
                    )
                )
                from django.conf import settings

                settings.LLM_PROVIDER = "adapters.llm.mock.UnavailableLLMProvider"
                from adapters.base import reset_adapter_cache

                reset_adapter_cache()

            for tenant, spec in tenants:
                self._scan(tenant, spec, cap=cap)

            for tenant, _ in tenants:
                self._work_cases(tenant, users, playbooks)

            self._poll_replies()

            for tenant, _ in tenants:
                self._reports(tenant)

            self._integrations(tenants[0][0], users)
            self._integrity()

        self._summary(password)

    # ── Steps ─────────────────────────────────────────────────────────────

    def _reset(self) -> None:
        """Delete the tenants and the operator accounts this command creates.

        Named addresses rather than a predicate on the row. There is no
        ``is_superuser`` on this User model — authorisation here is the role
        matrix, so the model is ``AbstractBaseUser`` without
        ``PermissionsMixin`` — and no other field distinguishes a seeded
        operator from one somebody made by hand: both are `is_staff`, and
        `super_admin` is a role the seed itself hands out.

        So the rule is explicit: everything in ``OPERATOR_USERS`` goes, and
        anything else stays. An account created with ``createsuperuser`` to
        reach the Django admin survives a reset, which is the point.

        Tenant deletion cascades, which is what removes tenant users, assets,
        cases, evidence and the rest.
        """
        from apps.accounts.models import User
        from apps.tenancy.models import Tenant

        self.stdout.write("Deleting existing tenants and their data…")
        seeded = [email for _, _, email, _, _ in OPERATOR_USERS]
        with system_context("demo reset"):
            Tenant.objects.all().delete()
            User.objects.filter(email__in=seeded).delete()

    def _catalogues(self) -> None:
        from apps.agents.services import ensure_prompt_templates
        from apps.integrations.services import seed_integrations
        from apps.scoring.services import seed_scoring_rules

        rules = seed_scoring_rules()
        integrations = seed_integrations()
        prompts = ensure_prompt_templates()
        self.stdout.write(
            f"Catalogues: {rules} scoring rule(s), {integrations} integration(s), "
            f"{prompts} prompt template(s)"
        )

    def _packages(self) -> dict[str, Any]:
        from apps.tenancy.models import Package, PackageLimit

        result: dict[str, Any] = {}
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
            result[spec["tier"]] = package

        self.stdout.write(f"Packages: {len(result)} tier(s) with limits as data")
        return result

    def _users(self, password: str) -> dict[str, Any]:
        from apps.accounts.models import User, UserStatus
        from apps.comms.services import ensure_preferences

        users: dict[str, Any] = {}

        for name, name_ar, email, role, locale in OPERATOR_USERS:
            user = User.objects.filter(email=email).first()
            if user is None:
                user = User.objects.create_user(
                    email=email,
                    password=password,
                    name=name,
                    name_ar=name_ar,
                    role=role,
                    scope="operator",
                    status=UserStatus.ACTIVE,
                    is_staff=role in {"super_admin", "operator_admin"},
                    locale=locale,
                )
            # A no-op while the deployment has no second factor, which is
            # the case for this phase. Where it does have one, it enrols and
            # confirms a TOTP device, so a demo sign-in is not blocked by an
            # enrolment screen the demonstrator did not expect.
            self._enrol_mfa(user)
            ensure_preferences(user)
            users[email] = user

        enrolled = " (MFA enrolled)" if self.totp_secrets else ""
        self.stdout.write(f"Operator users: {len(users)}{enrolled}")
        return users

    def _enrol_mfa(self, user) -> None:  # type: ignore[no-untyped-def]
        """Give the account a confirmed TOTP device, where the phase has one.

        Nothing to do while ``settings.MFA_ENABLED`` is off, as it is for
        this phase: sign-in is email and password only. Enrolling anyway
        would be worse than pointless. ``begin_totp_enrolment`` refuses
        outright with the factor switched off (FR-RBAC-02), so the seed
        would not merely print a secret nobody is asked for — it would
        fail partway through creating the operator accounts.

        Left in place rather than deleted, for the same reason the rest of
        the TOTP path was: flip ``MFA_ENABLED`` back on and the seeded
        accounts come back with working authenticators, instead of a demo
        that stops at an enrolment screen.
        """
        from apps.accounts.models import MfaDevice, MfaMethod
        from apps.accounts.services import begin_totp_enrolment, mfa_available

        if not mfa_available():
            return

        if user.mfa_devices.filter(confirmed_at__isnull=False).exists():
            return

        enrolment = begin_totp_enrolment(user, label="Seeded authenticator")
        MfaDevice.objects.filter(pk=enrolment.device_id).update(
            confirmed_at=timezone.now(), method=MfaMethod.TOTP, is_primary=True
        )
        user.mfa_enrolled = True
        user.save(update_fields=["mfa_enrolled", "updated_at"])
        # Printed at the end so a demonstrator can add it to an authenticator
        # app; it protects nothing real.
        self.totp_secrets[user.email] = enrolment.secret

    def _mailboxes(self) -> None:
        from apps.comms.models import Mailbox

        for purpose, address, label in (
            ("takedown", OPERATOR["takedowns"], "Takedown submissions"),
            ("escalation", OPERATOR["alerts"], "Escalation notices"),
            ("reports", OPERATOR["reports"], "Report delivery"),
            ("general", OPERATOR["general"], "General operations"),
        ):
            Mailbox.objects.update_or_create(
                address=address,
                defaults={
                    "label": label,
                    "purpose": purpose,
                    "transport": "mock",
                    "is_active": True,
                },
            )

        from apps.comms.services import verify_mailboxes

        verify_mailboxes()
        self.stdout.write("Mailboxes: 4 operator mailboxes, SPF/DKIM/DMARC checked")

    def _playbooks(self, users: dict[str, Any]) -> list[Any]:
        from apps.takedown.models import Playbook, PlaybookOutcome

        editor = users["f.aldosari@sentinel-mssp.example"]
        created = []

        for spec in PLAYBOOKS:
            outcome = spec.pop("outcome") if "outcome" in spec else (0, 0, 0.0)
            playbook, _ = Playbook.objects.update_or_create(
                provider=spec["provider"],
                defaults={**spec, "updated_by": editor, "is_active": True},
            )
            submitted, removed, hours = outcome
            PlaybookOutcome.objects.update_or_create(
                playbook=playbook,
                defaults={
                    "submitted_90d": submitted,
                    "removed_90d": removed,
                    "rejected_90d": max(0, submitted - removed - 2),
                    "median_hours": hours,
                },
            )
            created.append(playbook)

        self.stdout.write(f"Playbooks: {len(created)} provider(s) with observed outcomes")
        return created

    @transaction.atomic
    def _tenant(self, spec: dict[str, Any], packages: dict[str, Any], users: dict[str, Any]):  # type: ignore[no-untyped-def]
        from apps.accounts.models import User, UserStatus
        from apps.assets.models import AllowlistEntry, BrandAsset
        from apps.assets.services import add_allowlist_entry, create_asset
        from apps.comms.models import CcList
        from apps.comms.services import ensure_preferences
        from apps.escalation.services import upsert_contact
        from apps.tenancy.models import Tenant
        from apps.tenancy.services import create_tenant, record_brand_authorisation

        tenant = Tenant.objects.filter(short_name=spec["short_name"]).first()
        if tenant is None:
            tenant = create_tenant(
                name=spec["name"],
                name_ar=spec["name_ar"],
                short_name=spec["short_name"],
                sector=spec["sector"],
                sector_ar=spec["sector_ar"],
                package_tier=spec["tier"],
                mark=spec["mark"],
                accent=spec["accent"],
                default_cadence=spec["cadence"],
                hold_minutes=spec["hold_minutes"],
                locale=spec["locale"],
            )
            if spec["lifecycle"] == "active":
                from apps.tenancy.services import set_lifecycle

                set_lifecycle(tenant, "active")

        # Everything below is tenant-scoped, so it is written inside that
        # tenant's context — which is also what the RLS WITH CHECK clause
        # requires in production.
        with tenant_context(str(tenant.pk)):
            if spec["seed_expires"] and not tenant.brand_seed:
                record_brand_authorisation(
                    tenant,
                    authorising_party=f"{spec['name']} — Legal Affairs",
                    authorising_party_ar=f"{spec['name_ar']} — الشؤون القانونية",
                    document_name=f"brand-authorisation-{spec['short_name'].lower()}.pdf",
                    effective_from=date(2026, 1, 1),
                    expires_at=spec["seed_expires"],
                )

            for value in spec["domains"]:
                # A re-seed re-creates the same asset, which the uniqueness
                # constraint refuses. That refusal is the desired no-op.
                with suppress(Conflict, ValidationFailed):
                    create_asset(
                        tenant,
                        label=f"{spec['short_name']} primary domain",
                        label_ar=f"النطاق الرئيسي {spec['name_ar']}",
                        asset_type="domain",
                        value=value,
                        severity_floor="medium",
                    )

            for term in spec["brand_terms"]:
                # A re-seed re-creates the same asset, which the uniqueness
                # constraint refuses. That refusal is the desired no-op.
                with suppress(Conflict, ValidationFailed):
                    create_asset(
                        tenant,
                        label=f"Brand term: {term}",
                        label_ar=f"مصطلح العلامة: {term}",
                        asset_type="brand_term",
                        value=term,
                    )

            for handle in spec["handles"]:
                # A re-seed re-creates the same asset, which the uniqueness
                # constraint refuses. That refusal is the desired no-op.
                with suppress(Conflict, ValidationFailed):
                    create_asset(
                        tenant,
                        label=f"Social handle: @{handle}",
                        label_ar=f"حساب التواصل: @{handle}",
                        asset_type="social_handle",
                        value=handle,
                    )

            # The tenant's own domains must never raise a finding.
            for value in spec["domains"]:
                if not AllowlistEntry.objects.for_tenant(str(tenant.pk)).filter(
                    pattern=value
                ).exists():
                    add_allowlist_entry(
                        tenant,
                        pattern=value,
                        pattern_type=AllowlistEntry.PatternType.SUFFIX,
                        source=AllowlistEntry.Source.ONBOARDING,
                        note="Tenant primary domain, recorded at onboarding",
                        note_ar="النطاق الرئيسي للعميل، مُسجَّل عند التهيئة",
                    )

            # The reference login page, which is what stage one of the visual
            # ladder compares against (FR-AST-05, FR-SCORE-07). Without it a
            # cloned login page scores as an ordinary look-alike.
            if not BrandAsset.objects.for_tenant(str(tenant.pk)).filter(
                kind=BrandAsset.Kind.LOGIN_REFERENCE
            ).exists():
                from adapters.base import seed_for

                BrandAsset.objects.create(
                    tenant=tenant,
                    kind=BrandAsset.Kind.LOGIN_REFERENCE,
                    label=f"{spec['short_name']} authentication page",
                    phash=f"{seed_for('reference', spec['short_name']):016x}",
                    storage_path=f"{tenant.pk}/brand/login-reference.png",
                )
                BrandAsset.objects.create(
                    tenant=tenant,
                    kind=BrandAsset.Kind.COLOUR,
                    label="Primary brand colour",
                    colour_value=spec["accent"],
                )

            for report_type in CcList.ReportType.values:
                CcList.objects.get_or_create(
                    tenant=tenant,
                    report_type=report_type,
                    defaults={
                        "cc": [f"security@{spec['short_name'].lower()}.example"],
                        "bcc": [OPERATOR["reports"]],
                    },
                )

            upsert_contact(
                tenant,
                name="Operator duty responder",
                name_ar="مسؤول الاستجابة لدى المشغّل",
                email=OPERATOR["alerts"],
                tier="primary",
                role_title="Duty approver",
            )
            upsert_contact(
                tenant,
                name="Operator security lead",
                name_ar="قائد الأمن لدى المشغّل",
                email=OPERATOR["general"],
                tier="secondary",
                role_title="Security lead",
            )

            for name, name_ar, email, role, short, status, locale in TENANT_USERS:
                if short != spec["short_name"]:
                    continue
                if User.objects.filter(email=email).exists():
                    continue
                user = User.objects.create_user(
                    email=email,
                    password=DEFAULT_PASSWORD,
                    name=name,
                    name_ar=name_ar,
                    role=role,
                    scope="tenant",
                    tenant=tenant,
                    status=(
                        UserStatus.ACTIVE if status == "active" else UserStatus.INVITED
                    ),
                    locale=locale,
                )
                ensure_preferences(user)

        self.stdout.write(
            f"  {spec['short_name']}: assets, allowlist, brand reference, "
            f"contacts, distribution lists, portal users"
        )
        return tenant

    def _scan(self, tenant, spec: dict[str, Any], *, cap: int) -> None:  # type: ignore[no-untyped-def]
        """Run real scans. This is what produces cases, evidence and scores."""
        from apps.detection.services import discover_assets, run_scan

        if not tenant.is_scanning:
            return

        with tenant_context(str(tenant.pk)):
            summary = run_scan(tenant, trigger="scheduled", source="nrd", permutation_cap=cap)
            second = run_scan(tenant, trigger="scheduled", source="ct", permutation_cap=cap)
            discovery = discover_assets(tenant)

        self.stdout.write(
            f"  {spec['short_name']}: {summary.candidates + second.candidates} candidate(s) "
            f"-> {summary.raised + second.raised} case(s) opened, "
            f"{summary.updated + second.updated} updated, "
            f"{discovery['discovered']} host(s) discovered"
        )

    def _work_cases(self, tenant, users: dict[str, Any], playbooks: list[Any]) -> None:  # type: ignore[no-untyped-def]
        """Advance cases through the lifecycle, as analysts would.

        The point is to leave cases at every stage, so every screen has
        something real to show: new, triaged, investigating, confirmed,
        drafted, pending approval, submitted, resolved, and a false positive.

        Four-eyes is respected throughout — Omar drafts and Layla approves —
        because the service layer enforces it and the seed is not exempt.
        """
        from apps.cases.models import Case
        from apps.cases.services import mark_false_positive, transition
        from apps.escalation.services import qualifies, raise_escalation
        from apps.scoring.services import override_severity
        from apps.takedown.services import approve, draft, request_approval, submit

        analyst = users["o.siddiqui@sentinel-mssp.example"]
        approver = users["l.alharbi@sentinel-mssp.example"]

        with tenant_context(str(tenant.pk)):
            cases = list(
                Case.objects.for_tenant(str(tenant.pk)).order_by("-score", "-last_seen")
            )

        if not cases:
            return

        counts: dict[str, Any] = {
            "triaged": 0, "confirmed": 0, "submitted": 0, "fp": 0,
            "blocked": 0, "blocked_reason": "",
        }

        for index, case in enumerate(cases):
            stage = index % 7

            with self._as(analyst), tenant_context(str(tenant.pk)):
                if stage == 0:
                    continue  # left new

                transition(case, "triaged", reason="Reviewed in the morning queue",
                           reason_ar="تمت المراجعة في قائمة الصباح")
                counts["triaged"] += 1

                if stage == 1:
                    continue

                if stage == 2:
                    transition(
                        case, "investigating",
                        reason="Gathering infrastructure context",
                        reason_ar="جمع معلومات البنية التحتية",
                    )
                    continue

                if stage == 3:
                    mark_false_positive(
                        case,
                        reason=(
                            "Confirmed as a legitimate third-party reseller "
                            "page, not brand abuse."
                        ),
                        reason_ar="صفحة وكيل معتمد وليست إساءة استخدام للعلامة.",
                    )
                    counts["fp"] += 1
                    continue

                transition(case, "investigating", reason="Opened for investigation",
                           reason_ar="فتح التحقيق")
                transition(
                    case, "confirmed",
                    reason="Live credential form confirmed against the brand reference",
                    reason_ar="تأكيد وجود نموذج بيانات دخول مطابق لمرجع العلامة",
                )
                counts["confirmed"] += 1

                if stage == 4:
                    continue

                takedown = draft(case, use_agent=True).takedown
                request_approval(takedown)

            # Four-eyes: the approver is a different person from the drafter,
            # and the service refuses if they are not.
            with self._as(approver), tenant_context(str(tenant.pk)):
                if stage == 5:
                    continue  # left pending approval

                approve(takedown, note="Evidence verified; manifest complete")

                try:
                    submit(takedown, sandbox=True)
                except Conflict as exc:
                    # Expected for a tenant with no brand-seed authorisation:
                    # FR-TEN-06 blocks submission, and the right outcome for
                    # the demo is an approved takedown sitting in the queue
                    # with the reason visible — not a seed that crashes and
                    # not a control quietly bypassed.
                    counts["blocked"] += 1
                    counts["blocked_reason"] = exc.message
                    continue

                counts["submitted"] += 1

                case.refresh_from_db()
                if qualifies(case):
                    raise_escalation(case)

                if stage == 6 and case.severity in {"high", "critical"}:
                    override_severity(
                        case,
                        severity="critical" if case.severity == "high" else "high",
                        reason=(
                            "Severity raised after confirming the form posts "
                            "credentials to a third-party host."
                        ),
                        reason_ar="رُفع التصنيف بعد تأكيد إرسال البيانات إلى مضيف خارجي.",
                    )

        line = (
            f"  {tenant.short_name}: {counts['triaged']} triaged, "
            f"{counts['confirmed']} confirmed, {counts['submitted']} submitted, "
            f"{counts['fp']} false positive(s)"
        )
        if counts["blocked"]:
            line += (
                f", {counts['blocked']} blocked at submission "
                f"(no valid brand-seed authorisation — FR-TEN-06)"
            )
        self.stdout.write(line)

    def _poll_replies(self) -> None:
        """Read the synthetic provider replies and thread them (AC-M3-04).

        Some advance a takedown; the deliberately vague ones land in the
        ambiguous queue for a human (AC-M3-08), which is what gives the review
        queue real content.
        """
        from apps.comms.services import poll_mailboxes

        result = poll_mailboxes()
        self.stdout.write(
            f"Correspondence: {result.received} reply(ies) received, "
            f"{result.threaded} threaded, {result.acted} advanced a takedown, "
            f"{result.needs_review} routed to human review"
        )

    def _reports(self, tenant) -> None:  # type: ignore[no-untyped-def]
        """Generate reports, including a second version of one (AC-M1-07)."""
        from apps.reporting.services import (
            create_template,
            generate,
            list_templates,
            monthly_report_window,
            publish,
        )

        if not list_templates():
            create_template(
                name="Monthly brand protection report",
                name_ar="التقرير الشهري لحماية العلامة التجارية",
            )

        start, end = monthly_report_window()
        name = f"{tenant.short_name} monthly report — {start:%B %Y}"

        with tenant_context(str(tenant.pk)):
            first = generate(
                tenant,
                name=name,
                period_start=start,
                period_end=end,
                mode="detailed",
                language=tenant.locale,
            )
            # Regenerate so the demo has a superseded version to show: AC-M1-07
            # requires the first to remain retrievable and unaltered.
            second = generate(
                tenant,
                name=name,
                period_start=start,
                period_end=end,
                mode="detailed",
                language=tenant.locale,
            )
            generate(
                tenant,
                name=f"{tenant.short_name} executive summary — {start:%B %Y}",
                period_start=start,
                period_end=end,
                mode="executive_summary",
                language="en",
                formats=["pdf"],
            )

            if tenant.lifecycle == "active":
                # Publication needs at least one active portal user; a tenant
                # still onboarding may have none, and that is not an error.
                with suppress(Conflict):
                    publish(second)

        self.stdout.write(
            f"  {tenant.short_name}: report v{first.version_number} superseded by "
            f"v{second.version_number}, plus an executive summary"
        )

    def _integrations(self, tenant, users: dict[str, Any]) -> None:  # type: ignore[no-untyped-def]
        """One API key, one webhook and one CEF target, on the first tenant."""
        from apps.integrations.models import ApiKey, CefTarget, WebhookEndpoint
        from apps.integrations.services import create_webhook, issue_api_key, refresh_health

        admin = users["t.benali@sentinel-mssp.example"]

        with self._as(admin), tenant_context(str(tenant.pk)):
            if not ApiKey.objects.for_tenant(str(tenant.pk)).exists():
                issued = issue_api_key(
                    tenant,
                    label="SIEM integration",
                    scopes=["findings:read", "cases:read", "reports:read"],
                )
                self.api_key_secret = issued.secret

            if not WebhookEndpoint.objects.for_tenant(str(tenant.pk)).exists():
                created = create_webhook(
                    tenant,
                    url="https://siem.alnoor.example/hooks/brand-protection",
                    events=[
                        "finding.created",
                        "case.state_changed",
                        "escalation.triggered",
                        "takedown.submitted",
                        "takedown.resolved",
                        "report.published",
                    ],
                )
                self.webhook_secret = created.secret

            CefTarget.objects.get_or_create(
                tenant=tenant,
                host="siem.alnoor.example",
                defaults={"port": 6514, "protocol": "tls", "is_active": True},
            )

        refresh_health()
        self.stdout.write("Integrations: API key, signed webhook, CEF target, health refreshed")

    def _integrity(self) -> None:
        """Verify what the seed produced (FR-AUD-06).

        A seed that leaves a broken hash chain is worse than no seed: the
        first thing anyone does on the audit screen is press verify.
        """
        from apps.audit.services import run_integrity_check

        run = run_integrity_check()

        if run.passed:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Integrity: {run.audit_records} audit record(s) across "
                    f"{run.chains} chain(s) and {run.evidence_objects} evidence "
                    f"object(s) — all verified"
                )
            )
        else:
            self.stdout.write(
                self.style.ERROR(
                    f"Integrity: {run.mismatches} mismatch(es). "
                    f"First: {run.findings[0] if run.findings else 'unknown'}"
                )
            )

    # ── Helpers ───────────────────────────────────────────────────────────

    def _as(self, user):  # type: ignore[no-untyped-def]
        """Act as a named user, so four-eyes and audit attribution are real.

        Without this the seed would write every action as `system`, and the
        takedown approvals would never exercise the separation-of-duties
        check that AC-M3-03 is about.
        """
        return use_principal(
            Principal(
                actor_type="user",
                actor_id=str(user.pk),
                actor_label=user.name,
                role=user.role,
                scope=user.scope,
                tenant_id=str(user.tenant_id) if user.tenant_id else None,
                cross_tenant=user.tenant_id is None,
                correlation_id="seed",
            )
        )

    def _summary(self, password: str) -> None:
        from apps.accounts.models import User
        from apps.cases.models import Case
        from apps.common.context import cross_tenant_read
        from apps.detection.models import Candidate, Finding
        from apps.evidence.models import EvidenceObject

        with system_context("seed summary"), cross_tenant_read("seed summary"):
            counts = {
                "tenants": User.objects.filter(scope="tenant").count(),
                "cases": Case.objects.count(),
                "findings": Finding.objects.count(),
                "candidates": Candidate.objects.count(),
                "evidence": EvidenceObject.objects.count(),
            }

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Demo environment ready."))
        self.stdout.write("")
        self.stdout.write(
            f"  {counts['candidates']} candidates examined, {counts['findings']} findings, "
            f"{counts['cases']} cases, {counts['evidence']} evidence objects"
        )
        self.stdout.write("")
        self.stdout.write("  Sign in as:")
        self.stdout.write(
            f"    operator (approver)      l.alharbi@sentinel-mssp.example   {password}"
        )
        self.stdout.write(
            f"    operator (analyst)       o.siddiqui@sentinel-mssp.example  {password}"
        )
        self.stdout.write(
            f"    operator (super admin)   t.benali@sentinel-mssp.example    {password}"
        )
        self.stdout.write(
            f"    client portal (admin)    h.almutairi@alnoor.example        {password}"
        )
        self.stdout.write("")
        if self.totp_secrets:
            self.stdout.write(
                "  Operator accounts require a second factor (NFR-SEC-04). Add "
                "one of these TOTP secrets to an authenticator app:"
            )
            for email, secret in self.totp_secrets.items():
                self.stdout.write(f"    {email:34s} {secret}")
        else:
            self.stdout.write(
                "  Email and password only: this deployment has no second "
                "factor (MFA_ENABLED is off), so no code is asked for."
            )
        self.stdout.write("")

        if self.api_key_secret:
            self.stdout.write("  Machine credentials, shown once:")
            self.stdout.write(f"    X-API-Key        {self.api_key_secret}")
            if self.webhook_secret:
                self.stdout.write(f"    webhook secret   {self.webhook_secret}")
            self.stdout.write("")
        self.stdout.write(
            "  Every adapter is mock-backed: no live feed, browser, model "
            "gateway or mailbox is configured, and every screen says so."
        )
