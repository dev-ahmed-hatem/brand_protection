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
from .base import BASE_DIR, env, env_bool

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

LOGGING["handlers"]["console"]["formatter"] = "plain"  # noqa: F405
