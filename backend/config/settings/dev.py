"""Development settings: SQLite, in-process Celery, mock adapters.

A checkout runs with nothing installed but Python. That is deliberate — there
is no Docker or PostgreSQL on a typical developer machine here — but it comes
with a caveat worth stating plainly rather than discovering later:

SQLite has no row-level security. In production, RLS is the control that
makes AC-M1-08 true ("a direct database query without tenant context returns
zero rows"). Here, that guarantee comes only from the application-layer
scoping in apps.common.scoping, which returns an empty queryset when no
tenant context is bound. The scoping layer is identical on both engines, so
it is genuinely exercised by the test suite — but a passing test run on
SQLite does not prove the production RLS policies are correct. The RLS
policies have their own tests, which skip on SQLite and run in CI against
PostgreSQL.
"""

from __future__ import annotations

from .base import *  # noqa: F403
from .base import BASE_DIR, env, env_bool, env_int

DEBUG = True
ALLOWED_HOSTS = ["*"]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "dev.sqlite3",
        "OPTIONS": {
            # Concurrent reads while a write is in flight; without WAL, a
            # Celery task and a request contend hard enough to see
            # "database is locked" in ordinary use.
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;",
            "transaction_mode": "IMMEDIATE",
            "timeout": 20,
        },
    }
}

# No Redis on a dev machine: tasks run inline, in-process. Call sites are
# unchanged, so the same code path is exercised; only the transport differs.
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", True)
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_URL = env("CELERY_BROKER_URL", "memory://")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", "cache+memory://")

# ── Cache: in-memory by default, shared on request ────────────────────────
# Locmem is right for the ordinary case — a checkout runs with nothing
# installed, and a per-process cache is faster and needs no table. It is wrong
# for one specific case, which is why this is a switch rather than a constant:
#
# The RDAP per-registry budget and the per-tenant scan lock both live in the
# cache. With locmem the budget is counted *per process* — so `runserver` and a
# `manage.py` scan each believe they have the full 60 lookups a minute, which is
# how an IP gets blocked by a registry — and the lock is not shared at all, so
# two passes can run over the same tenant and count one detection twice.
# base.py §Cache explains the same reasoning for a deployment.
#
# Locmem also loses everything on reload, which costs more than it looks: the
# positive and negative RDAP answers are what make a second scan of the same
# brand fast, and a demonstration that has to re-ask the registry for three
# hundred domains it already asked about this morning is a demonstration that
# runs for ten minutes in front of somebody.
#
# Set DEV_SHARED_CACHE=1 to use base.py's DatabaseCache instead. It needs the
# table once:  manage.py createcachetable
if not env_bool("DEV_SHARED_CACHE", False):
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "brand-protection-dev",
        }
    }

# A fixed development master key, so a re-seed does not orphan the tenant
# data encryption keys it wrapped last time. Derived from a published phrase
# rather than generated, which is exactly why it protects nothing: it is in
# version control and is only ever the default on the dev settings module.
MASTER_ENCRYPTION_KEY = env(
    "MASTER_ENCRYPTION_KEY", "SYqxVJZE2bvSS8um1Pke4m2CHLpsWwTmOyA8-pHt-04="
)

SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

# ── Signing in during a demonstration ─────────────────────────────────────
# Two separate annoyances, dealt with separately.
#
# The credential itself: DEV_AUTH_BYPASS opens
# GET /api/v1/auth/dev-sign-in?as=<who>, which mints a real session for a
# seeded account with no password and no second factor. The sign-in screen,
# the TOTP challenge and the enrolment flow are all untouched and still work
# — this is an extra door, not a removed lock.
#
# The session expiring underneath you: the production policy signs you out
# after 30 idle minutes and 12 hours absolute, which during a long
# walkthrough means signing in again mid-demo. Here a session lasts a month
# and never idles out. SESSION_COOKIE_AGE is recomputed because base.py
# derived it from the absolute lifetime before this override.

DEV_AUTH_BYPASS = env_bool("DEV_AUTH_BYPASS", False)

#: Who you are when you have not signed in. A short name from
#: services.DEV_IDENTITIES or an email address. `layla` is an operator, so
#: the console works with no sign-in at all; set DEV_AUTH_USER=hessa to make
#: the client portal the default surface instead.
DEV_AUTH_USER = env("DEV_AUTH_USER", "layla")

# ── Second factor: off for this phase ─────────────────────────────────────
# Email and password only. Flip either value back to True — or set the
# environment variable — and the whole TOTP path returns: the challenge, the
# enrolment screen, recovery codes and the per-tenant floor are all still
# here and still tested. Nothing was removed to achieve this.
#
# The two questions stay separate, as `services.policy_requires_mfa` and
# `services.mfa_required_for` explain. With both floors down, a sign-in
# needs a code only if that user has enrolled a factor *themselves*, which
# is why the profile screen stops offering enrolment while this is off —
# opting in during a phase with no second factor would lock somebody out of
# a platform that is not asking anyone else for one.
#
# NFR-SEC-04 compels a second factor for operator accounts in a real
# deployment. This is a development default, and base.py still defaults
# MFA_OPERATOR_REQUIRED to True, so a production process does not inherit
# this by forgetting a variable.
MFA_ENABLED = env_bool("MFA_ENABLED", False)
MFA_OPERATOR_REQUIRED = env_bool("MFA_OPERATOR_REQUIRED", False)
MFA_TENANT_REQUIRED = env_bool("MFA_TENANT_REQUIRED", False)

SESSION_ABSOLUTE_HOURS = env_int("SESSION_ABSOLUTE_HOURS", 24 * 30)
SESSION_IDLE_MINUTES = env_int("SESSION_IDLE_MINUTES", 60 * 24 * 30)
SESSION_COOKIE_AGE = SESSION_ABSOLUTE_HOURS * 3600

if DEV_AUTH_BYPASS:
    # Installed here rather than in base.py so that a production process
    # never loads it, whatever its environment variables say.
    #
    # The position is not cosmetic. It goes after SessionPolicyMiddleware,
    # which returns early for an unauthenticated request and so leaves the
    # fabricated user alone instead of trying to expire a session that does
    # not exist; and before PrincipalContextMiddleware, which reads
    # request.user to bind the principal and the tenant.
    # Copied rather than mutated in place: `from .base import *` binds the
    # same list object, and inserting into it would edit base's own setting.
    MIDDLEWARE = list(MIDDLEWARE)  # noqa: F405
    MIDDLEWARE.insert(
        MIDDLEWARE.index("apps.accounts.middleware.SessionPolicyMiddleware") + 1,
        "apps.accounts.middleware.DevAutoSignInMiddleware",
    )

LOGGING["handlers"]["console"]["formatter"] = "plain"  # noqa: F405
