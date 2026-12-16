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
from .base import env, env_int
from .guards import assert_production_safe
from .hardening import *  # noqa: F403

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

# ── Adapters: real by default here ────────────────────────────────────────
# base.py defaults to the mocks so a checkout runs with nothing configured.
# That default is wrong for a deployment: a production process that fell back
# to a mock would badge itself honestly on the health screen and still be a
# platform quietly generating its own evidence. Naming the live classes here
# means a misconfiguration is a startup failure or a `not_configured` adapter,
# both of which are visible, rather than a silent substitution.
#
# Still overridable by environment: a staging instance may genuinely want the
# mock capture adapter because it has no Chromium.

FEED_PROVIDER = env("FEED_PROVIDER", "adapters.feeds.live.LiveFeedProvider")
CAPTURE_PROVIDER = env("CAPTURE_PROVIDER", "adapters.capture.live.LiveCaptureProvider")
LLM_PROVIDER = env("LLM_PROVIDER", "adapters.llm.live.HttpLLMProvider")
MAIL_TRANSPORT = env("MAIL_TRANSPORT", "adapters.mail.live.SmtpImapMailTransport")

# ── Deployment self-checks ────────────────────────────────────────────────
# Last, so the message names everything that is wrong rather than only the
# first thing. Every check guards a misconfiguration that is otherwise silent;
# the reasoning per check is in guards.py.

assert_production_safe()
