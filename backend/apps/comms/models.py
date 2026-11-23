"""Mailboxes, correspondence, notifications and distribution lists.

``Message`` holds *all* correspondence in one table — outbound takedown
submissions, inbound provider replies, report deliveries, client replies —
because threading is the point. AC-M3-04 requires a reply to be threaded to
its submission, and AC-M3-08 requires a client reply confirming remediation to
update the case while an ambiguous reply is routed to a human instead of being
guessed. Both of those are impossible across separate tables keyed differently.

``parsed_intent`` is where the guessing stops. An inbound reply is classified,
and ``ambiguous`` is a first-class outcome rather than a fallback: a reply the
classifier is not sure about goes to the review queue, which is exactly what
AC-M3-08 asks for.
"""

from __future__ import annotations

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.enums import Locale, Severity
from apps.common.models import TenantScopedModel, TimestampedModel, UUIDModel


class Mailbox(UUIDModel, TimestampedModel):
    """One operator sending address (A-05: four mailboxes behind Graph).

    Not tenant-scoped. The operator submits takedowns from its own abuse
    mailboxes on behalf of a client; sending as the client would be both a
    deliverability problem and a misrepresentation of who is making the
    request.
    """

    address = models.EmailField(unique=True)
    label = models.CharField(max_length=120)
    purpose = models.CharField(
        max_length=20,
        choices=[
            ("takedown", _("Takedown submissions")),
            ("escalation", _("Escalation notices")),
            ("reports", _("Report delivery")),
            ("general", _("General")),
        ],
        default="general",
    )
    #: Reflects FR-COM-01 / ADR-009: Graph in the cloud, SMTP+IMAP on
    #: premise, behind one interface.
    transport = models.CharField(
        max_length=20,
        choices=[("microsoft_graph", "Microsoft Graph"), ("smtp", "SMTP/IMAP"), ("mock", "Mock")],
        default="mock",
    )
    is_active = models.BooleanField(default=True)
    spf_pass = models.BooleanField(default=False)
    dkim_pass = models.BooleanField(default=False)
    dmarc_policy = models.CharField(max_length=10, blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["label"]

    def __str__(self) -> str:
        return f"{self.label} <{self.address}>"


class Message(TenantScopedModel):
    """One piece of correspondence, in or out."""

    class Direction(models.TextChoices):
        OUTBOUND = "outbound", _("Outbound")
        INBOUND = "inbound", _("Inbound")

    class Intent(models.TextChoices):
        #: Deliberately includes `ambiguous`: see the module docstring.
        ACKNOWLEDGEMENT = "acknowledgement", _("Acknowledged receipt")
        REMOVED = "removed", _("Content removed")
        REJECTED = "rejected", _("Request rejected")
        MORE_INFO = "more_info", _("More information requested")
        REMEDIATION_CONFIRMED = "remediation_confirmed", _("Remediation confirmed")
        AUTO_REPLY = "auto_reply", _("Automatic reply")
        AMBIGUOUS = "ambiguous", _("Ambiguous — needs a human")
        UNCLASSIFIED = "unclassified", _("Not yet classified")

    direction = models.CharField(max_length=10, choices=Direction.choices, db_index=True)
    mailbox = models.ForeignKey(
        Mailbox, on_delete=models.SET_NULL, null=True, blank=True, related_name="messages"
    )

    from_address = models.CharField(max_length=320)
    to_addresses = models.JSONField(default=list, blank=True)
    cc_addresses = models.JSONField(default=list, blank=True)
    bcc_addresses = models.JSONField(default=list, blank=True)

    subject = models.TextField(blank=True)
    body = models.TextField(blank=True)
    body_ar = models.TextField(blank=True)
    language = models.CharField(max_length=2, choices=Locale.choices, default=Locale.EN)

    # ── Threading (AC-M3-04) ──────────────────────────────────────────────
    message_id = models.CharField(max_length=255, blank=True, db_index=True)
    in_reply_to = models.CharField(max_length=255, blank=True, db_index=True)
    references = models.JSONField(default=list, blank=True)

    case = models.ForeignKey(
        "cases.Case", on_delete=models.CASCADE, null=True, blank=True, related_name="messages"
    )
    takedown = models.ForeignKey(
        "takedown.Takedown",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="messages",
    )
    report_instance = models.ForeignKey(
        "reporting.ReportInstance",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="messages",
    )

    parsed_intent = models.CharField(
        max_length=24, choices=Intent.choices, default=Intent.UNCLASSIFIED, db_index=True
    )
    #: Why the classifier reached that intent, so an ambiguous routing can be
    #: explained to the analyst who has to resolve it.
    intent_reason = models.CharField(max_length=255, blank=True)
    intent_reason_ar = models.CharField(max_length=255, blank=True)
    intent_confidence = models.FloatField(null=True, blank=True)
    #: Cleared once a human has dealt with an ambiguous reply.
    needs_review = models.BooleanField(default=False, db_index=True)
    reviewed_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    sent_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    delivery_status = models.CharField(max_length=20, default="pending")
    delivery_error = models.TextField(blank=True)
    #: True when sent through the mock transport, so demo correspondence is
    #: never mistaken for a real submission to a provider.
    sandbox = models.BooleanField(default=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant", "-created_at"]),
            models.Index(fields=["takedown", "created_at"]),
            models.Index(fields=["needs_review", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.direction} {self.subject[:50]}"

    @property
    def at(self):  # type: ignore[no-untyped-def]
        return self.sent_at or self.received_at or self.created_at


class Notification(TenantScopedModel):
    """FR-COM-10 — an in-app notification mirroring an email.

    ``emailed_at`` is kept so the two channels can be *seen* to agree. A
    notification that claims an email went out when none did is worse than no
    notification, because it stops someone chasing it.
    """

    class Kind(models.TextChoices):
        ESCALATION = "escalation", _("Escalation")
        APPROVAL = "approval", _("Approval")
        REPLY = "reply", _("Reply")
        REPORT = "report", _("Report")
        SYSTEM = "system", _("System")
        QUOTA = "quota", _("Quota")

    recipient = models.ForeignKey(
        "accounts.User", on_delete=models.CASCADE, related_name="notifications"
    )
    kind = models.CharField(max_length=12, choices=Kind.choices, db_index=True)
    severity = models.CharField(max_length=16, choices=Severity.choices, blank=True)

    title = models.CharField(max_length=200)
    title_ar = models.CharField(max_length=200, blank=True)
    body = models.TextField(blank=True)
    body_ar = models.TextField(blank=True)
    #: Deep link into the console or portal.
    href = models.CharField(max_length=500, blank=True)

    at = models.DateTimeField(default=timezone.now, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    emailed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantScopedModel.Meta):
        ordering = ["-at"]
        indexes = [models.Index(fields=["recipient", "-at"])]

    def __str__(self) -> str:
        return self.title

    @property
    def read(self) -> bool:
        return self.read_at is not None


class NotificationPreference(models.Model):
    """One row of a user's notification matrix.

    ``locked`` is the important column. Some notifications cannot be switched
    off — an escalation nobody sees is the failure the hold timer exists to
    prevent — so the preference exists in the matrix and is refused rather
    than being silently absent from the screen.
    """

    user = models.ForeignKey(
        "accounts.User", on_delete=models.CASCADE, related_name="notification_preferences"
    )
    key = models.CharField(max_length=60)
    in_app = models.BooleanField(default=True)
    email = models.BooleanField(default=True)
    locked = models.BooleanField(default=False)

    class Meta:
        ordering = ["key"]
        constraints = [
            models.UniqueConstraint(fields=["user", "key"], name="uniq_user_notify_pref")
        ]

    def __str__(self) -> str:
        return f"{self.user_id}:{self.key}"


class CcList(TenantScopedModel):
    """FR-ADM-05 / FR-COM-04 — per-tenant, per-report-type CC and BCC."""

    class ReportType(models.TextChoices):
        MONTHLY = "monthly", _("Monthly report")
        QUARTERLY = "quarterly", _("Quarterly report")
        INCIDENT = "incident", _("Incident report")
        TAKEDOWN_UPDATE = "takedown_update", _("Takedown update")

    report_type = models.CharField(max_length=20, choices=ReportType.choices)
    cc = models.JSONField(default=list, blank=True)
    bcc = models.JSONField(default=list, blank=True)
    updated_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta(TenantScopedModel.Meta):
        ordering = ["report_type"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "report_type"], name="uniq_tenant_cc_list"
            )
        ]

    def __str__(self) -> str:
        return f"{self.report_type} CC for {self.tenant_id}"
