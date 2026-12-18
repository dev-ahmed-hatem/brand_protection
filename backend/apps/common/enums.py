"""Vocabulary shared with the frontend.

Every union in ``frontend/src/lib/types.ts`` has its counterpart here, with
the same member values in the same order. The TypeScript file notes that
"where the spec names a state machine, the union here is exhaustive"; the same
holds on this side, and the two are checked against each other by
``tests/test_vocabulary.py``, which parses the TypeScript and fails on drift.

Ordering matters in one place in particular: SEVERITY_ORDER is the sort order
the case list uses, so it is critical-first, not alphabetical.
"""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _


class Severity(models.TextChoices):
    CRITICAL = "critical", _("Critical")
    HIGH = "high", _("High")
    MEDIUM = "medium", _("Medium")
    LOW = "low", _("Low")
    INFORMATIONAL = "informational", _("Informational")


#: Sort order for severity, most severe first. Mirrors SEVERITY_ORDER.
SEVERITY_ORDER: list[str] = [
    Severity.CRITICAL,
    Severity.HIGH,
    Severity.MEDIUM,
    Severity.LOW,
    Severity.INFORMATIONAL,
]

SEVERITY_RANK: dict[str, int] = {s: i for i, s in enumerate(SEVERITY_ORDER)}


class CaseState(models.TextChoices):
    """FR-CASE-02."""

    NEW = "new", _("New")
    TRIAGED = "triaged", _("Triaged")
    INVESTIGATING = "investigating", _("Investigating")
    CONFIRMED = "confirmed", _("Confirmed")
    TAKEDOWN_DRAFTED = "takedown_drafted", _("Takedown drafted")
    PENDING_APPROVAL = "pending_approval", _("Pending approval")
    SUBMITTED = "submitted", _("Submitted")
    UNDER_REVIEW = "under_review", _("Under review")
    RESOLVED_REMOVED = "resolved_removed", _("Resolved — removed")
    RESOLVED_REJECTED = "resolved_rejected", _("Resolved — rejected")
    CLOSED_FALSE_POSITIVE = "closed_false_positive", _("Closed — false positive")
    CLOSED_NO_ACTION = "closed_no_action", _("Closed — no action")
    REOPENED = "reopened", _("Reopened")


#: States that count as open work. Mirrors OPEN_STATES.
OPEN_STATES: list[str] = [
    CaseState.NEW,
    CaseState.TRIAGED,
    CaseState.INVESTIGATING,
    CaseState.CONFIRMED,
    CaseState.TAKEDOWN_DRAFTED,
    CaseState.PENDING_APPROVAL,
    CaseState.SUBMITTED,
    CaseState.UNDER_REVIEW,
    CaseState.REOPENED,
]

TERMINAL_STATES: list[str] = [
    CaseState.RESOLVED_REMOVED,
    CaseState.RESOLVED_REJECTED,
    CaseState.CLOSED_FALSE_POSITIVE,
    CaseState.CLOSED_NO_ACTION,
]


class AbuseType(models.TextChoices):
    PHISHING = "phishing", _("Phishing")
    CLONED_LOGIN = "cloned_login", _("Cloned login page")
    TYPOSQUAT = "typosquat", _("Typosquat")
    HOMOGLYPH = "homoglyph", _("Homoglyph")
    COMBOSQUAT = "combosquat", _("Combosquat")
    PARKED = "parked", _("Parked")
    JOB_FRAUD = "job_fraud", _("Job fraud")
    SOCIAL_IMPERSONATION = "social_impersonation", _("Social impersonation")
    EXECUTIVE_IMPERSONATION = "executive_impersonation", _("Executive impersonation")
    CERT_ANOMALY = "cert_anomaly", _("Certificate anomaly")
    SUBDOMAIN_TAKEOVER_RISK = "subdomain_takeover_risk", _("Subdomain takeover risk")


class HostingState(models.TextChoices):
    """FR-DOM-09."""

    UNREGISTERED = "unregistered", _("Unregistered")
    REGISTERED_NO_DNS = "registered_no_dns", _("Registered, no DNS")
    PARKED = "parked", _("Parked")
    LIVE_CONTENT = "live_content", _("Live content")
    LIVE_LOGIN_FORM = "live_login_form", _("Live login form")
    REDIRECTS_TO_LEGITIMATE = "redirects_to_legitimate", _("Redirects to legitimate")
    #: A social profile, an app listing or a marketplace seller has no hosting
    #: state at all. The field is mandatory and defaults to `unregistered`,
    #: which on a non-domain finding reads as a claim that the account does not
    #: exist — the opposite of what was observed.
    NOT_APPLICABLE = "not_applicable", _("Not applicable")


class DetectionSource(models.TextChoices):
    CT = "ct", _("Certificate Transparency")
    NRD = "nrd", _("Newly registered domains")
    META = "meta", _("Meta")
    EASM = "easm", _("External asset discovery")
    MANUAL = "manual", _("Manual")
    #: A platform's own search or lookup endpoint — YouTube's Data API, the
    #: App Store's search API, Meta's business discovery.
    SOCIAL = "social", _("Platform API")
    #: An official web-search API, scoped to one platform with `site:`. The
    #: route of last resort, and the only one available for the platforms that
    #: removed or never offered a public search: Facebook Pages, TikTok,
    #: LinkedIn, Google Play.
    WEBSEARCH = "websearch", _("Web search")


class CandidateSource(models.TextChoices):
    CT = "ct", _("Certificate Transparency")
    NRD = "nrd", _("Newly registered domains")
    PERMUTATION = "permutation", _("Permutation")
    META = "meta", _("Meta")
    EASM = "easm", _("External asset discovery")
    MANUAL = "manual", _("Manual")
    SOCIAL = "social", _("Platform API")
    WEBSEARCH = "websearch", _("Web search")
    #: A handle generated from a brand term and then confirmed against the
    #: platform, as distinct from one the platform itself returned.
    HANDLE = "handle", _("Handle permutation")


class AssetType(models.TextChoices):
    BRAND_TERM = "brand_term", _("Brand term")
    DOMAIN = "domain", _("Domain")
    SOCIAL_HANDLE = "social_handle", _("Social handle")
    EXECUTIVE = "executive", _("Executive")
    EMAIL_DOMAIN = "email_domain", _("Email domain")
    APP_IDENTIFIER = "app_identifier", _("App identifier")


class Platform(models.TextChoices):
    """Where a non-domain impersonation lives (FR-CASE-01, FR-SOC-02).

    A finding needs this because a handle is only unique *within* a platform:
    ``@stcpay.ksa`` on Instagram and on TikTok are two different accounts run by
    possibly two different people, and deduplicating them onto one case would
    merge two abuses into one and halve the count a client reads in a report.

    Ordered by how a report reads rather than alphabetically. SOW §6 names six
    social platforms; the three Meta-adjacent ones come first because they are
    the ones the proposal commits to.
    """

    INSTAGRAM = "instagram", _("Instagram")
    FACEBOOK = "facebook", _("Facebook")
    WHATSAPP = "whatsapp", _("WhatsApp")
    X = "x", _("X")
    LINKEDIN = "linkedin", _("LinkedIn")
    TIKTOK = "tiktok", _("TikTok")
    SNAPCHAT = "snapchat", _("Snapchat")
    YOUTUBE = "youtube", _("YouTube")
    TELEGRAM = "telegram", _("Telegram")
    APP_STORE = "app_store", _("Apple App Store")
    GOOGLE_PLAY = "google_play", _("Google Play")
    MARKETPLACE = "marketplace", _("Marketplace")


#: Platforms whose findings are social-account impersonation, as opposed to an
#: application listing or a marketplace seller. Used to pick the abuse type and
#: the takedown playbook kind without a second table.
SOCIAL_PLATFORMS: frozenset[str] = frozenset(
    {
        Platform.INSTAGRAM, Platform.FACEBOOK, Platform.WHATSAPP, Platform.X,
        Platform.LINKEDIN, Platform.TIKTOK, Platform.SNAPCHAT, Platform.YOUTUBE,
        Platform.TELEGRAM,
    }
)

#: Platform to takedown playbook kind, so routing does not need a branch per
#: platform. Marketplaces have no kind of their own yet (DEV-03).
PLAYBOOK_KIND_FOR_PLATFORM: dict[str, str] = {
    **dict.fromkeys(SOCIAL_PLATFORMS, "social"),
    Platform.APP_STORE: "app_store",
    Platform.GOOGLE_PLAY: "app_store",
}


class Cadence(models.TextChoices):
    HOURLY = "hourly", _("Hourly")
    EVERY_6H = "every_6h", _("Every 6 hours")
    EVERY_12H = "every_12h", _("Every 12 hours")
    DAILY = "daily", _("Daily")
    WEEKLY = "weekly", _("Weekly")


#: Minutes between runs for each cadence, used by the scheduler.
CADENCE_MINUTES: dict[str, int] = {
    Cadence.HOURLY: 60,
    Cadence.EVERY_6H: 360,
    Cadence.EVERY_12H: 720,
    Cadence.DAILY: 1440,
    Cadence.WEEKLY: 10080,
}


class PackageTier(models.TextChoices):
    BASIC = "basic", _("Basic")
    PRO = "pro", _("Pro")
    ENTERPRISE = "enterprise", _("Enterprise")


class TenantLifecycle(models.TextChoices):
    ONBOARDING = "onboarding", _("Onboarding")
    ACTIVE = "active", _("Active")
    SUSPENDED = "suspended", _("Suspended")
    OFFBOARDING = "offboarding", _("Offboarding")
    CLOSED = "closed", _("Closed")


class Role(models.TextChoices):
    SUPER_ADMIN = "super_admin", _("Super administrator")
    OPERATOR_ADMIN = "operator_admin", _("Operator administrator")
    ANALYST = "analyst", _("Analyst")
    APPROVER = "approver", _("Approver")
    CLIENT_ADMIN = "client_admin", _("Client administrator")
    CLIENT_VIEWER = "client_viewer", _("Client viewer")
    API_SERVICE = "api_service", _("API service")


class Milestone(models.TextChoices):
    M1 = "M1", "M1"
    M2 = "M2", "M2"
    M3 = "M3", "M3"


class ActorKind(models.TextChoices):
    USER = "user", _("User")
    AGENT = "agent", _("Agent")
    SYSTEM = "system", _("System")


class EvidenceKind(models.TextChoices):
    SCREENSHOT_FULL = "screenshot_full", _("Full-page screenshot")
    SCREENSHOT_VIEWPORT = "screenshot_viewport", _("Viewport screenshot")
    DOM = "dom", _("DOM")
    HEADERS = "headers", _("HTTP headers")
    RDAP = "rdap", _("RDAP")
    DNS = "dns", _("DNS")
    HAR = "har", _("HAR")
    TLS = "tls", _("TLS")
    CAPTURE_FAILURE = "capture_failure", _("Capture failure")
    #: FR-SOC-06. A profile screenshot is a screenshot, but naming it
    #: separately is what lets the evidence tab caption it as a profile rather
    #: than as a page, and lets a report count the two kinds apart.
    PROFILE_SCREENSHOT = "profile_screenshot", _("Profile screenshot")
    #: The account identifier, display name, handle, follower count, creation
    #: date and verification state, as the platform reported them. Stored as
    #: evidence rather than as columns because what a platform will tell you
    #: differs per platform and per access level (FR-SOC-08).
    PROFILE_METADATA = "profile_metadata", _("Profile metadata")


class TakedownState(models.TextChoices):
    DRAFTED = "drafted", _("Drafted")
    PENDING_APPROVAL = "pending_approval", _("Pending approval")
    APPROVED = "approved", _("Approved")
    SUBMITTED = "submitted", _("Submitted")
    ACKNOWLEDGED = "acknowledged", _("Acknowledged")
    UNDER_REVIEW = "under_review", _("Under review")
    REMOVED = "removed", _("Removed")
    REJECTED = "rejected", _("Rejected")
    NO_RESPONSE = "no_response", _("No response")
    ESCALATED = "escalated", _("Escalated")
    WITHDRAWN = "withdrawn", _("Withdrawn")


class TakedownChannel(models.TextChoices):
    EMAIL = "email", _("Email")
    API = "api", _("API")
    WEB_FORM_MANUAL = "web_form_manual", _("Web form (manual)")


class PlaybookKind(models.TextChoices):
    REGISTRAR = "registrar", _("Registrar")
    REGISTRY = "registry", _("Registry")
    HOSTING = "hosting", _("Hosting provider")
    SOCIAL = "social", _("Social platform")
    CDN = "cdn", _("CDN")
    APP_STORE = "app_store", _("App store")
    MARKETPLACE = "marketplace", _("Marketplace")


class AgentKind(models.TextChoices):
    TRIAGE = "triage", _("Triage")
    INVESTIGATION = "investigation", _("Investigation")
    TAKEDOWN = "takedown", _("Takedown")
    REPORTING = "reporting", _("Reporting")
    SEARCH = "search", _("Search assistant")


class ReviewerDecision(models.TextChoices):
    ACCEPTED = "accepted", _("Accepted")
    REJECTED = "rejected", _("Rejected")
    PENDING = "pending", _("Pending")


class TimeoutPolicy(models.TextChoices):
    """FR-ESC-05. Default is hold_indefinitely, per D-08 and RISK-01."""

    HOLD_INDEFINITELY = "hold_indefinitely", _("Hold indefinitely")
    AUTO_PROCEED = "auto_proceed", _("Proceed automatically")


class EscalationOutcome(models.TextChoices):
    APPROVED = "approved", _("Approved")
    MODIFIED = "modified", _("Modified")
    CANCELLED = "cancelled", _("Cancelled")
    #: FR-ESC-06 — never recorded as a human approval.
    ACTED_ON_TIMEOUT = "acted_on_timeout", _("Acted on timeout")
    STILL_PENDING = "still_pending", _("Still pending")


class AuditCategory(models.TextChoices):
    AUTH = "auth", _("Authentication")
    CONFIG = "config", _("Configuration")
    CASE = "case", _("Case")
    TAKEDOWN = "takedown", _("Takedown")
    ESCALATION = "escalation", _("Escalation")
    REPORT = "report", _("Report")
    DATA_ACCESS = "data_access", _("Data access")
    SCAN = "scan", _("Scan")
    AGENT = "agent", _("Agent")


class AuditDecision(models.TextChoices):
    """FR-AUD-05 — separates a human decision from a timer expiry."""

    HUMAN_APPROVED = "human_approved", _("Human approved")
    ACTED_ON_TIMEOUT = "acted_on_timeout", _("Acted on timeout")


class ApiScope(models.TextChoices):
    FINDINGS_READ = "findings:read", _("Read findings")
    CASES_READ = "cases:read", _("Read cases")
    CASES_WRITE = "cases:write", _("Write cases")
    REPORTS_READ = "reports:read", _("Read reports")
    ASSETS_WRITE = "assets:write", _("Write assets")
    WEBHOOKS_MANAGE = "webhooks:manage", _("Manage webhooks")


class WebhookEvent(models.TextChoices):
    FINDING_CREATED = "finding.created", "finding.created"
    FINDING_SEVERITY_CHANGED = "finding.severity_changed", "finding.severity_changed"
    CASE_STATE_CHANGED = "case.state_changed", "case.state_changed"
    ESCALATION_TRIGGERED = "escalation.triggered", "escalation.triggered"
    ESCALATION_DECIDED = "escalation.decided", "escalation.decided"
    TAKEDOWN_SUBMITTED = "takedown.submitted", "takedown.submitted"
    TAKEDOWN_RESOLVED = "takedown.resolved", "takedown.resolved"
    REPORT_PUBLISHED = "report.published", "report.published"


class ReportMode(models.TextChoices):
    DETAILED = "detailed", _("Detailed")
    EXECUTIVE_SUMMARY = "executive_summary", _("Executive summary")


class Locale(models.TextChoices):
    EN = "en", "English"
    AR = "ar", "العربية"
