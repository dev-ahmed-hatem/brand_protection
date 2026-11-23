"""Production settings: PostgreSQL with row-level security, Redis, hardening.

The application connects as a role that is *not* the table owner and does not
hold BYPASSRLS (Architecture §5, layer 2). Migrations run as a separate
privileged role, configured as the `migrator` database alias and used by
nothing else. If both roles are the same, RLS is silently a no-op against the
owner unless FORCE ROW LEVEL SECURITY is set — which the RLS migration does
set, but relying on that alone would make a misconfiguration invisible, so
the check below refuses to boot on it.
"""

from __future__ import annotations

from .base import *  # noqa: F403
from .base import env, env_bool, env_int

DEBUG = False

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB"),
        "USER": env("POSTGRES_APP_USER"),
        "PASSWORD": env("POSTGRES_APP_PASSWORD"),
        "HOST": env("POSTGRES_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": env_int("POSTGRES_CONN_MAX_AGE", 60),
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {
            "sslmode": env("POSTGRES_SSLMODE", "prefer"),
            "application_name": "brand-protection-app",
        },
    },
    # Used only by `migrate` (see MIGRATION_DATABASE_ALIAS). Holds DDL rights
    # and table ownership; the request path never touches it.
    "migrator": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB"),
        "USER": env("POSTGRES_MIGRATOR_USER"),
        "PASSWORD": env("POSTGRES_MIGRATOR_PASSWORD"),
        "HOST": env("POSTGRES_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 0,
        "OPTIONS": {
            "sslmode": env("POSTGRES_SSLMODE", "prefer"),
            "application_name": "brand-protection-migrator",
        },
    },
}

if DATABASES["default"]["USER"] == DATABASES["migrator"]["USER"]:
    raise RuntimeError(
        "POSTGRES_APP_USER must differ from POSTGRES_MIGRATOR_USER. The "
        "application role must not own the tables it queries, or row-level "
        "security stops being a meaningful control (Architecture §5)."
    )

# Tenant context is bound with SET LOCAL, which is transaction-scoped. The
# middleware opens the transaction; this keeps a pooled connection from ever
# carrying a stale tenant id into the next request.
TENANT_GUC_ENABLED = True

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": env("REDIS_CACHE_URL", "redis://localhost:6379/2"),
    }
}

MASTER_ENCRYPTION_KEY = env("MASTER_ENCRYPTION_KEY")

# ── Transport and browser hardening (NFR-SEC) ─────────────────────────────

SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = env_int("SECURE_HSTS_SECONDS", 31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
X_FRAME_OPTIONS = "DENY"
USE_X_FORWARDED_HOST = True

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
