"""Settings shared by every environment.

Engine-specific behaviour lives in dev.py / prod.py. The split exists for one
reason that matters: PostgreSQL row-level security is the primary tenant
isolation control in production (Architecture §5, D-05), and SQLite has no
equivalent. Everything portable — the application-layer tenant scoping in
apps.common.scoping — is therefore unconditional and identical on both
engines, and RLS is added on top where the engine supports it. Neither layer
is permitted to be the only one in production.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent

load_dotenv(BASE_DIR / ".env")


def env(key: str, default: str | None = None) -> str:
    value = os.environ.get(key, default)
    if value is None:
        raise RuntimeError(f"Required environment variable {key} is not set")
    return value


def env_bool(key: str, default: bool) -> bool:
    raw = os.environ.get(key)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_int(key: str, default: int) -> int:
    raw = os.environ.get(key)
    return int(raw) if raw else default


def env_float(key: str, default: float) -> float:
    raw = os.environ.get(key)
    return float(raw) if raw else default


def env_list(key: str, default: str = "") -> list[str]:
    raw = os.environ.get(key, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


# ── Core ──────────────────────────────────────────────────────────────────

SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-only-insecure-key-change-in-production")
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.admin",
    "django_celery_beat",
    # Module boundaries per Architecture §2. Each app owns its models and
    # exposes a service-layer function set; cross-module access goes through
    # those functions, never directly into another module's models.
    "apps.common",
    "apps.tenancy",
    "apps.accounts",
    "apps.audit",
    "apps.assets",
    "apps.detection",
    "apps.evidence",
    "apps.scoring",
    "apps.cases",
    "apps.agents",
    "apps.escalation",
    "apps.takedown",
    "apps.reporting",
    "apps.comms",
    "apps.integrations",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Order matters: correlation id first, so every later log line and audit
    # row carries it; the session policy next, so an expired session is
    # rejected before a view runs; principal context last, so it binds a
    # tenant only for a request that survived the policy check.
    "apps.common.middleware.CorrelationIdMiddleware",
    "apps.accounts.middleware.SessionPolicyMiddleware",
    "apps.common.middleware.PrincipalContextMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

AUTH_USER_MODEL = "accounts.User"

# Argon2 first: the threat model includes a stolen database dump, and PBKDF2
# at Django's default iteration count is the weakest link in that scenario.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ── Internationalisation (FR-I18N) ────────────────────────────────────────

LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("ar", "Arabic")]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "Asia/Riyadh"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── Sessions (NFR-SEC-05, PlatformSettings.session) ───────────────────────
# The frontend authenticates with Django's own session cookie, proxied by
# Next.js route handlers, so the browser never holds a bearer token and a
# session can genuinely be revoked server-side.

SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_NAME = "bp_session"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_SAVE_EVERY_REQUEST = True
CSRF_COOKIE_NAME = "bp_csrftoken"
CSRF_COOKIE_HTTPONLY = False  # the Next.js proxy must read it to echo the header
CSRF_HEADER_NAME = "HTTP_X_CSRFTOKEN"

SESSION_ABSOLUTE_HOURS = env_int("SESSION_ABSOLUTE_HOURS", 12)
SESSION_IDLE_MINUTES = env_int("SESSION_IDLE_MINUTES", 30)
SESSION_COOKIE_AGE = SESSION_ABSOLUTE_HOURS * 3600
SESSION_INVALIDATE_ON_ROLE_CHANGE = env_bool("SESSION_INVALIDATE_ON_ROLE_CHANGE", True)

# ── Multi-factor authentication (NFR-SEC-04) ──────────────────────────────

#: Whether a second factor exists in this deployment at all.
#:
#: A third question, kept apart from the two floors below for the same
#: reason they are kept apart from each other. The floors answer "who is
#: compelled to hold one"; this answers "is one on offer". Off, nobody is
#: challenged and nobody may enrol — including a user who already holds a
#: confirmed device, who would otherwise still be challenged by their own
#: standing opt-in and would find themselves the only person on the
#: platform needing an authenticator.
#:
#: Devices are left in place when this is off. Turning it back on restores
#: the factors people already had rather than making everyone enrol again.
MFA_ENABLED = env_bool("MFA_ENABLED", True)

MFA_OPERATOR_REQUIRED = env_bool("MFA_OPERATOR_REQUIRED", True)
MFA_TENANT_REQUIRED = env_bool("MFA_TENANT_REQUIRED", False)
MFA_ISSUER = env("MFA_ISSUER", "Brand Protection Platform")
MFA_TOTP_SKEW_STEPS = 1
MFA_CHALLENGE_TTL_MINUTES = env_int("MFA_CHALLENGE_TTL_MINUTES", 10)

# ── Demonstration convenience: sign in without a credential ───────────────
# Off here, and refused outright unless DEBUG is also on (see
# apps.accounts.services.dev_sign_in). It exists so a walkthrough of a seeded
# demo environment does not need a password and a TOTP code at every identity
# switch. It is NOT a feature flag that production may ever set: the guard is
# deliberately `DEBUG and this`, so a production deployment cannot enable it
# by environment variable alone.

DEV_AUTH_BYPASS = env_bool("DEV_AUTH_BYPASS", False)

#: Who an unauthenticated request is treated as when the bypass is on and
#: apps.accounts.middleware.DevAutoSignInMiddleware is installed (dev only).
#: A short name from services.DEV_IDENTITIES, or any account's email address.
DEV_AUTH_USER = env("DEV_AUTH_USER", "layla")

# ── Retention and privacy (FR-FDB, PDPL) ──────────────────────────────────

RETENTION_YEARS = env_int("RETENTION_YEARS", 7)
EXPORT_LINK_TTL_MINUTES = env_int("EXPORT_LINK_TTL_MINUTES", 60)

# ── Backup and restore targets (NFR-REL-02) ───────────────────────────────
# The recovery objectives the deployment commits to. They are targets, not
# measurements: backups are taken by the database operator, not by this
# application, so the two timestamps below are set by whatever takes them and
# are empty until something does. The health screen reports them exactly as
# it finds them — an invented "last backup 03:00" is the kind of reassurance
# that is discovered to be false during the first real restore.

BACKUP_RPO_HOURS = env_int("BACKUP_RPO_HOURS", 6)
BACKUP_RTO_HOURS = env_int("BACKUP_RTO_HOURS", 4)
BACKUP_LAST_AT = env("BACKUP_LAST_AT", "")
BACKUP_LAST_RESTORE_TEST_AT = env("BACKUP_LAST_RESTORE_TEST_AT", "")

# ── Envelope encryption (DEV-01) ──────────────────────────────────────────
# Per-tenant data encryption keys wrapped under a master key, so destroying a
# tenant key crypto-shreds that tenant's data (FR-FDB-08).

MASTER_ENCRYPTION_KEY = os.environ.get("MASTER_ENCRYPTION_KEY", "")

# ── Evidence store ────────────────────────────────────────────────────────

EVIDENCE_ROOT = Path(os.environ.get("EVIDENCE_ROOT", str(BASE_DIR / "evidence_store")))

# ── Celery (ADR-004) ──────────────────────────────────────────────────────

CELERY_BROKER_URL = env("CELERY_BROKER_URL", "redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")
CELERY_TASK_ALWAYS_EAGER = False
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"

# ── Adapters: the four external subsystems ────────────────────────────────
# Every external dependency sits behind one interface. The AI operator is not
# built yet, so all four default to their deterministic mock implementation.
# Pointing a setting at a real implementation is the only change needed when
# one lands; no caller changes.

FEED_PROVIDER = env("FEED_PROVIDER", "adapters.feeds.mock.MockFeedProvider")
CAPTURE_PROVIDER = env("CAPTURE_PROVIDER", "adapters.capture.mock.MockCaptureProvider")
LLM_PROVIDER = env("LLM_PROVIDER", "adapters.llm.mock.MockLLMProvider")
MAIL_TRANSPORT = env("MAIL_TRANSPORT", "adapters.mail.mock.MockMailTransport")

LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_MODEL = env("LLM_MODEL", "mock-reasoner-v1")
LLM_MAX_RETRIES = env_int("LLM_MAX_RETRIES", 2)
LLM_MONTHLY_CAP_USD = env_float("LLM_MONTHLY_CAP_USD", 60.0)
# Agents run only on high and critical findings; the rule engine handles the
# long tail at zero marginal cost (Architecture §7.5).
AGENT_MIN_SEVERITY = env("AGENT_MIN_SEVERITY", "high")

# ── Live feed adapter ─────────────────────────────────────────────────────
# Only read by adapters.feeds.live. The mock ignores all of it.
#
# The three TTLs and the budget are the cost controls that make 3,000 RDAP
# lookups per asset per scan survivable against a real registry. Raising the
# budget without measuring the registry's own limit is how an IP gets blocked.

FEED_HTTP_TIMEOUT = env_float("FEED_HTTP_TIMEOUT", 10.0)
FEED_DNS_TIMEOUT = env_float("FEED_DNS_TIMEOUT", 5.0)
FEED_TLS_TIMEOUT = env_float("FEED_TLS_TIMEOUT", 6.0)
FEED_USER_AGENT = env(
    "FEED_USER_AGENT",
    "brand-protection-platform/0.1 (+abuse monitoring; contact: abuse@example.com)",
)

#: RDAP queries allowed per registry per minute before work is deferred.
RDAP_BUDGET_PER_MINUTE = env_int("RDAP_BUDGET_PER_MINUTE", 60)
#: How long "not registered" is trusted. The overwhelming majority answer, and
#: the one that almost never changes between two scans of the same permutation.
RDAP_NEGATIVE_TTL = env_int("RDAP_NEGATIVE_TTL", 21600)   # 6 hours
#: How long a registration record is trusted. Shorter, because registrar,
#: nameservers and expiry all move and all carry scoring weight.
RDAP_POSITIVE_TTL = env_int("RDAP_POSITIVE_TTL", 86400)   # 24 hours
#: IANA's TLD-to-RDAP-service map. Rarely changes; refetched daily.
RDAP_BOOTSTRAP_URL = env("RDAP_BOOTSTRAP_URL", "https://data.iana.org/rdap/dns.json")
RDAP_BOOTSTRAP_TTL = env_int("RDAP_BOOTSTRAP_TTL", 86400)

DNS_CACHE_TTL = env_int("DNS_CACHE_TTL", 900)             # 15 minutes
TLS_CACHE_TTL = env_int("TLS_CACHE_TTL", 3600)
NETWORK_CACHE_TTL = env_int("NETWORK_CACHE_TTL", 86400)

#: Reputation enrichment is free-tier and key-gated. With no key the adapter
#: reports `unknown` rather than pretending a clean verdict (A-17).
VIRUSTOTAL_API_KEY = os.environ.get("VIRUSTOTAL_API_KEY", "")
REPUTATION_CACHE_TTL = env_int("REPUTATION_CACHE_TTL", 86400)

# ── Live capture adapter ──────────────────────────────────────────────────
# Only read by adapters.capture.live. The mock ignores all of it.

#: Sent on every captured page. Identifying the crawler is what keeps an
#: ordinary retrieval (FR-DOM-13) from reading as evasion.
CAPTURE_USER_AGENT = env(
    "CAPTURE_USER_AGENT",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36 brand-protection-platform/0.1",
)
#: FR-CAP-09. Honoured by the scheduler, not by the adapter: one browser
#: context per capture is already serial within a worker.
CAPTURE_CONCURRENCY = env_int("CAPTURE_CONCURRENCY", 2)
CAPTURE_TIMEOUT_SECONDS = env_int("CAPTURE_TIMEOUT_SECONDS", 30)

# ── Detection, scoring and escalation defaults ────────────────────────────

PERMUTATION_CAP = env_int("PERMUTATION_CAP", 3000)
DEFAULT_HOLD_MINUTES = env_int("DEFAULT_HOLD_MINUTES", 30)
DEFAULT_ESCALATION_TIMEOUT_POLICY = env("DEFAULT_ESCALATION_TIMEOUT_POLICY", "hold_indefinitely")
ESCALATION_SECONDARY_FRACTION = env_float("ESCALATION_SECONDARY_FRACTION", 0.5)
SCAN_FAILURE_ALERT_THRESHOLD = env_int("SCAN_FAILURE_ALERT_THRESHOLD", 3)

# ── API ───────────────────────────────────────────────────────────────────

API_DEFAULT_PAGE_SIZE = env_int("API_DEFAULT_PAGE_SIZE", 50)
API_MAX_PAGE_SIZE = env_int("API_MAX_PAGE_SIZE", 200)
API_KEY_DEFAULT_RATE_LIMIT_PER_MIN = env_int("API_KEY_DEFAULT_RATE_LIMIT_PER_MIN", 120)
WEBHOOK_MAX_ATTEMPTS = env_int("WEBHOOK_MAX_ATTEMPTS", 5)

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:3000")
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", "http://localhost:3000")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {"()": "apps.common.logging.JsonFormatter"},
        "plain": {"format": "%(levelname)s %(name)s %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "json"},
    },
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
    "loggers": {
        "django.db.backends": {"level": "WARNING", "propagate": True},
    },
}
