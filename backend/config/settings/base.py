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

#: The value ``SECRET_KEY`` falls back to when nothing is configured.
#:
#: Named rather than inlined so a deployment module can refuse to boot on it.
#: A default is kept because a checkout must run with nothing set up, and the
#: cost of that convenience is that a forgotten environment variable in
#: production is silent — so prod.py and pythonanywhere.py both assert against
#: this exact string. The constant is the assertion's only reason to exist.
INSECURE_DEV_SECRET_KEY = "dev-only-insecure-key-change-in-production"

SECRET_KEY = env("DJANGO_SECRET_KEY", INSECURE_DEV_SECRET_KEY)
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

#: Where the browser reaches the frontend, with no trailing slash.
#:
#: Every link that leaves the system — a password reset, an invitation, an
#: escalation decision link — is a path in the code and has to become an
#: absolute URL before it is put in an email. Nothing composes it at the call
#: site: apps.common.links.absolute_url is the one place that joins the two,
#: and it refuses rather than sending a half-formed link.
PUBLIC_APP_URL = env("PUBLIC_APP_URL", "http://localhost:3000").rstrip("/")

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

# ── Brand: the operator's own identity ────────────────────────────────────
# Display copy rather than configuration — the name on the product. It lives
# here because the backend writes it into email subjects, takedown letters,
# report covers, the admin chrome and the authenticator-app issuer, and a
# rebrand should not mean a grep across six apps. The frontend holds the
# matching copy in ``frontend/src/lib/brand.ts``.
#
# Two Arabic forms, deliberately. ``name_ar`` carries the kasra under the ح
# (U+0650, sitting between the ح and the ص) and is the wordmark: what a
# reader sees, and what a screen reader needs in order to say ḥiṣnak rather
# than ḥasanak. ``name_ar_plain`` is the same word without the mark, and it is
# what anything a machine compares has to use — a diacritic is a real
# codepoint, so the two are unequal in every equality test, index lookup, slug
# and filename in the system, and nobody types a kasra into a search box.
#
# ``name_ar_phrase`` is the form for a running Arabic sentence. Bare, the name
# reads as the noun it literally is — "your fortress" — so
# "أكمل تسجيلك في حِصنك" parses as "complete your registration in your
# fortress". Prefixed with منصة it reads as the proper noun it is meant to
# be. Use the bare form only where the name stands alone.
BRAND = {
    "name": "Hisnak",
    "name_ar": "حِصنك",
    "name_ar_plain": "حصنك",
    "name_ar_phrase": "منصة حِصنك",
    #: ASCII, lowercase. User agents, slugs, anything that has to survive a
    #: URL, a filename or a header value.
    "slug": "hisnak",
    "tagline": "Brand Protection Platform",
    "tagline_ar": "منصة حماية العلامة التجارية",
    #: Reserved TLD. A deployment overrides the real one through the mailbox
    #: settings; this is what the demo seeds.
    "mail_domain": "hisnak.example",
}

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
#: Shown in every user's authenticator app and embedded in the otpauth URI,
#: so it stays ASCII Latin: Arabic plus a combining mark renders
#: unpredictably there and some apps truncate it.
MFA_ISSUER = env("MFA_ISSUER", BRAND["name"])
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

# ── Cache ─────────────────────────────────────────────────────────────────
# The cache is not only a cache. Three things depend on it being shared
# between processes rather than private to one:
#
#   * the per-tenant scan lock (apps.detection.tasks.exclusive) — with a
#     per-process cache, two workers both believe they hold it;
#   * the RDAP per-registry rate budget (adapters.feeds.live._spend) — with a
#     per-process cache the budget is multiplied by the process count, which
#     is how an IP gets blocked by a registry;
#   * the RDAP/DNS/TLS answer TTLs, which stop being a cost control.
#
# So the default here is the database rather than LocMem: slower, and correct
# on any host. A deployment with Redis overrides it (prod.py) and a single
# developer process overrides it the other way (dev.py). What must not happen
# is a multi-process deployment falling back to LocMem silently.
#
# Run `manage.py createcachetable` once per deployment that uses this default.

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "bp_cache",
        "TIMEOUT": 300,
        "OPTIONS": {"MAX_ENTRIES": 50000, "CULL_FREQUENCY": 4},
    }
}

# ── Celery (ADR-004) ──────────────────────────────────────────────────────

CELERY_BROKER_URL = env("CELERY_BROKER_URL", "redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")
CELERY_TASK_ALWAYS_EAGER = False
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"

#: The periodic work. Defined once in apps.common.schedule and read from
#: here by `celery beat`; a host with cron but no beat runs the same list
#: through `manage.py run_due_jobs`. That module imports nothing from
#: Django, which is what makes importing it from a
#: settings module safe: the app registry is not loaded yet, and a module
#: that reached for a model here would fail at import.
from apps.common.schedule import beat_schedule  # noqa: E402

CELERY_BEAT_SCHEDULE = beat_schedule()

# ── Adapters: the four external subsystems ────────────────────────────────
# Every external dependency sits behind one interface, and all four now have a
# real implementation as well as a mock:
#
#   feeds    adapters.feeds.live.LiveFeedProvider        (enrichment + collection)
#   capture  adapters.capture.live.LiveCaptureProvider   (Chromium, and report PDFs)
#   llm      adapters.llm.live.HttpLLMProvider           (OpenAI-compatible contract)
#   mail     adapters.mail.live.SmtpImapMailTransport    (SMTP out, IMAP back)
#
# The default stays on the mock *here* because a checkout must run with nothing
# configured — no API key, no mailbox, no browser — and because the test suite
# and `seed_demo` both depend on deterministic answers. The deployment modules
# point at the live classes; see prod.py.
#
# Pointing a setting at a different implementation is the only change needed.
# No caller knows which one answered.

FEED_PROVIDER = env("FEED_PROVIDER", "adapters.feeds.mock.MockFeedProvider")
CAPTURE_PROVIDER = env("CAPTURE_PROVIDER", "adapters.capture.mock.MockCaptureProvider")
LLM_PROVIDER = env("LLM_PROVIDER", "adapters.llm.mock.MockLLMProvider")
MAIL_TRANSPORT = env("MAIL_TRANSPORT", "adapters.mail.mock.MockMailTransport")
SOCIAL_PROVIDER = env("SOCIAL_PROVIDER", "adapters.social.mock.MockSocialProvider")

LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_MODEL = env("LLM_MODEL", "mock-reasoner-v1")
LLM_MAX_RETRIES = env_int("LLM_MAX_RETRIES", 2)
LLM_MONTHLY_CAP_USD = env_float("LLM_MONTHLY_CAP_USD", 60.0)
# Agents run only on high and critical findings; the rule engine handles the
# long tail at zero marginal cost (Architecture §7.5).
AGENT_MIN_SEVERITY = env("AGENT_MIN_SEVERITY", "high")

# ── Live LLM provider (ADR-008, AI_Build_State §5 option P-1) ─────────────
# Only read by adapters.llm.live. The mock ignores all of it.
#
# One adapter against the OpenAI-compatible chat-completions contract, which is
# what makes the on-premise commitment (SOW §4.3) a change of LLM_BASE_URL
# rather than a second code path: vLLM, Ollama, llama.cpp, LM Studio and every
# hosted gateway serve it.

LLM_HTTP_TIMEOUT = env_float("LLM_HTTP_TIMEOUT", 60.0)
#: Ask the provider to constrain output to the agent's JSON schema where it
#: supports it. Reduces retries; never replaces validation — the citation check
#: against shown evidence ids is ours and no provider knows about it.
LLM_JSON_SCHEMA_MODE = env_bool("LLM_JSON_SCHEMA_MODE", True)

#: Price per 1,000 tokens, per model id, in USD.
#:
#: Here rather than fetched, because a spend cap computed from a price the
#: application guessed is not a cap. Prices change faster than this file, which
#: is why the date below travels with them and the health screen reports it.
#: A model with no entry is refused rather than priced at zero — see
#: LLM_ALLOW_UNPRICED.
LLM_PRICES_VERIFIED_ON = env("LLM_PRICES_VERIFIED_ON", "")
LLM_PRICES: dict[str, dict[str, float]] = {}

#: Per-deployment override for the configured model, so a price can be
#: corrected without a release. Both must be set for the override to apply.
LLM_PRICE_PER_1K_IN = env_float("LLM_PRICE_PER_1K_IN", -1.0)
LLM_PRICE_PER_1K_OUT = env_float("LLM_PRICE_PER_1K_OUT", -1.0)

#: Run with an unpriced model, recording every call at zero cost.
#:
#: Off by default, and the default is the point: the per-tenant and global
#: spend caps (FR-AI-06) are enforced against recorded cost, so an unpriced
#: model silently removes them. Turn it on deliberately for a locally hosted
#: model, where the marginal cost per call genuinely is zero.
LLM_ALLOW_UNPRICED = env_bool("LLM_ALLOW_UNPRICED", False)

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
    f"{BRAND['slug']}-platform/0.1 (+abuse monitoring; contact: abuse@example.com)",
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

# ── Collection sources (FR-DOM-05, FR-EASM-01) ────────────────────────────
# Free sources only at the outset (A-17), which shapes each of these.

#: Certificate transparency, read directly from a log over RFC 6962. A cursor
#: into a CT log is a tree index, which is what makes this a genuine resumable
#: feed rather than a repeated search: ``get-sth`` gives the current size and
#: ``get-entries`` returns a range.
#:
#: Any log that serves the API will do. Argon and Xenon shard by certificate
#: expiry year, so a deployment points at the shard covering the current year
#: and moves it on in January; a log outside its shard range answers with an
#: empty tree rather than an error, which the health screen reports as a feed
#: with nothing in it.
CT_LOG_URL = env("CT_LOG_URL", "")
#: Entries per request. Logs cap this independently — most at 256 or 1,000 —
#: and return fewer without complaint, which the adapter handles.
CT_BATCH_SIZE = env_int("CT_BATCH_SIZE", 256)

#: Per-apex subdomain discovery reads crt.sh rather than a log directly: the
#: question is "every name ever certified under this apex", which is a search,
#: and a tree walk is the wrong shape for it.
CRT_SH_URL = env("CRT_SH_URL", "https://crt.sh")

#: Directory where newly-registered-domain lists are dropped.
#:
#: There is no free NRD firehose over HTTP. The sources that exist are ICANN
#: CZDS zone files (access applied for, action #14) and the daily lists some
#: registries publish — all of them downloads, which is why this is a directory
#: rather than a URL. One domain per line, ``#`` for comments; the file's own
#: name is the cursor, so a file is read once and a re-run does not re-ingest
#: yesterday's list. Unset, the feed says it is not configured rather than
#: reporting an empty day.
NRD_SOURCE_DIR = env("NRD_SOURCE_DIR", "")

#: Reputation enrichment is free-tier and key-gated. With no key the adapter
#: reports `unknown` rather than pretending a clean verdict (A-17).
VIRUSTOTAL_API_KEY = os.environ.get("VIRUSTOTAL_API_KEY", "")
REPUTATION_CACHE_TTL = env_int("REPUTATION_CACHE_TTL", 86400)

# ── Social, app-store and marketplace sources (FR-SOC-01 … 08) ────────────
#
# Read only by adapters.social.live. The mock ignores all of it.
#
# The shape of this block is the shape of the problem: there is no single
# social API, and the platforms do not offer the same thing as each other.
# Two can be searched by name, four can only be reached through an official
# web search scoped with `site:`, and two can confirm a handle but never
# propose one. Each source below says which it is, so an unconfigured
# deployment can report *which* platforms it cannot see rather than reporting
# that social monitoring is unavailable (FR-SOC-08).
#
# Nothing here scrapes. FR-SOC-01 forbids it with no permitted fallback, so
# where a platform has no search the route is a search engine's own API —
# which is a thing search engines are for — and never automated browsing of an
# authenticated platform surface.

#: YouTube Data API v3. The only social platform with a genuine public name
#: search, and a free key is enough for it. `search.list` costs 100 of a
#: default 10,000 daily quota units, so this is 100 searches a day — which is
#: why results are cached for SOCIAL_CACHE_TTL rather than re-fetched per scan.
YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEY", "")

#: Apple's iTunes Search API needs no credential at all, so there is nothing
#: to configure but the storefront. Reviews, ratings and availability are
#: per-country, and a Saudi tenant cares about the Saudi storefront.
APPSTORE_COUNTRY = env("APPSTORE_COUNTRY", "sa")

#: The scoped web search: `brave`, `google` or `bing`. The free tiers differ by
#: an order of magnitude — Brave allows 2,000 queries a month and Google
#: Programmable Search 100 a day — so which one a deployment uses is a
#: deployment decision, not a code one.
WEB_SEARCH_PROVIDER = env("WEB_SEARCH_PROVIDER", "brave")
WEB_SEARCH_API_KEY = os.environ.get("WEB_SEARCH_API_KEY", "")
#: Google Programmable Search needs a search-engine id as well as a key.
GOOGLE_PSE_CX = env("GOOGLE_PSE_CX", "")
#: Marketplaces have no enum of their own and no takedown path yet (DEV-03),
#: so the hosts to search are configuration rather than code. Regional by
#: nature: noon and Jumia matter here where eBay does not.
WEB_SEARCH_MARKETPLACE_SITES = env_list(
    "WEB_SEARCH_MARKETPLACE_SITES", "amazon.sa,noon.com,ebay.com"
)

#: Meta. `business_discovery` answers about one Instagram handle at a time and
#: needs an Instagram Business account of our own to ask through — it is not a
#: search and no credential makes it one. Business verification takes four to
#: eight weeks and can be refused (RISK-02), so both of these stay empty until
#: it is granted and the capability matrix says which one is missing.
META_APP_TOKEN = os.environ.get("META_APP_TOKEN", "")
IG_BUSINESS_ACCOUNT_ID = env("IG_BUSINESS_ACCOUNT_ID", "")

#: X API v2 user lookup. Not available on the free tier — it needs Basic or
#: above — which is stated here because "it returned nothing" and "we are not
#: paying for this" look identical from the outside.
X_BEARER_TOKEN = os.environ.get("X_BEARER_TOKEN", "")

#: Requests per source per minute. Lower than the RDAP budget because these are
#: smaller free tiers, and because a daily quota exhausted at eleven in the
#: morning cannot be recovered by waiting a minute.
SOCIAL_BUDGET_PER_MINUTE = env_int("SOCIAL_BUDGET_PER_MINUTE", 20)
#: How long a search result is trusted. A day: a brand's impersonators do not
#: change between breakfast and lunch, and YouTube's quota does not survive a
#: second opinion.
SOCIAL_CACHE_TTL = env_int("SOCIAL_CACHE_TTL", 86400)
SOCIAL_HTTP_TIMEOUT = env_float("SOCIAL_HTTP_TIMEOUT", 15.0)
#: Candidate handles generated per brand term per social scan. Far smaller than
#: the domain cap: a handle costs an API call against a small free tier where a
#: permutation costs an RDAP lookup against a registry that allows sixty a
#: minute.
HANDLE_CAP = env_int("HANDLE_CAP", 150)

# ── Live capture adapter ──────────────────────────────────────────────────
# Only read by adapters.capture.live. The mock ignores all of it.

#: Sent on every captured page. Identifying the crawler is what keeps an
#: ordinary retrieval (FR-DOM-13) from reading as evasion.
CAPTURE_USER_AGENT = env(
    "CAPTURE_USER_AGENT",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    f"Chrome/131.0.0.0 Safari/537.36 {BRAND['slug']}-platform/0.1",
)
#: FR-CAP-09. Honoured by the scheduler, not by the adapter: one browser
#: context per capture is already serial within a worker.
CAPTURE_CONCURRENCY = env_int("CAPTURE_CONCURRENCY", 2)
CAPTURE_TIMEOUT_SECONDS = env_int("CAPTURE_TIMEOUT_SECONDS", 30)

# ── Live mail transport (FR-COM-01, ADR-009) ──────────────────────────────
# Only read by adapters.mail.live. The mock ignores all of it.
#
# Both halves are configured, because takedown correspondence is a
# conversation: sending is the easy half, and the half carrying the
# requirements is reading replies back and threading them to the submission
# that provoked them (AC-M3-04). A transport with no IMAP configured can send
# and will never learn what the provider said.

SMTP_HOST = env("SMTP_HOST", "")
SMTP_PORT = env_int("SMTP_PORT", 587)
SMTP_USER = env("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
#: STARTTLS on 587, implicit TLS on 465. Both are TLS; the difference is when.
SMTP_USE_TLS = env_bool("SMTP_USE_TLS", True)
SMTP_USE_SSL = env_bool("SMTP_USE_SSL", False)
SMTP_TIMEOUT = env_float("SMTP_TIMEOUT", 30.0)

IMAP_HOST = env("IMAP_HOST", "")
IMAP_PORT = env_int("IMAP_PORT", 993)
IMAP_USER = env("IMAP_USER", "")
IMAP_PASSWORD = os.environ.get("IMAP_PASSWORD", "")
IMAP_USE_SSL = env_bool("IMAP_USE_SSL", True)
IMAP_TIMEOUT = env_float("IMAP_TIMEOUT", 30.0)
IMAP_FOLDER = env("IMAP_FOLDER", "INBOX")
#: Most messages read per poll. A ceiling rather than a target: a mailbox left
#: unpolled for a week should not turn one scheduled run into a thousand-message
#: fetch that times out and makes no progress at all.
IMAP_MAX_PER_POLL = env_int("IMAP_MAX_PER_POLL", 100)

#: The domain whose SPF, DKIM and DMARC are checked (AC-M0-06). Defaults to the
#: domain of the SMTP user, which is the address these messages are sent from.
MAIL_SENDING_DOMAIN = env("MAIL_SENDING_DOMAIN", "")
#: DKIM selectors to look for. There is no way to enumerate them from DNS — a
#: selector is only discoverable from a signed message — so a deployment names
#: the one it signs with.
MAIL_DKIM_SELECTORS = env_list("MAIL_DKIM_SELECTORS", "default,selector1,google,k1")

#: Send every outbound message to this address instead of its real recipient.
#:
#: The sandbox that RISK-08 calls for: it exercises drafting, attachment,
#: sending, threading and reply parsing with no third-party impact, which is
#: what makes end-to-end takedown testing possible without filing a real report
#: against somebody. The original recipients travel in X-Original-* headers so
#: the message still says who it was for.
MAIL_SANDBOX_REDIRECT = env("MAIL_SANDBOX_REDIRECT", "")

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
