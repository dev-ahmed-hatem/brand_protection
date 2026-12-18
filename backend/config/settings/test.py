"""Test settings. Defaults to SQLite so the suite runs anywhere; point
   DJANGO_SETTINGS_MODULE at this module with POSTGRES_* set and
   TEST_DATABASE_ENGINE=postgres to run the same suite against PostgreSQL,
   which is what makes the row-level-security tests meaningful."""

from __future__ import annotations

import os

from .base import *  # noqa: F403
from .base import env

DEBUG = False

if os.environ.get("TEST_DATABASE_ENGINE", "sqlite") == "postgres":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("POSTGRES_DB", "brand_protection_test"),
            "USER": env("POSTGRES_APP_USER", "bp_app"),
            "PASSWORD": env("POSTGRES_APP_PASSWORD", "bp_app"),
            "HOST": env("POSTGRES_HOST", "localhost"),
            "PORT": env("POSTGRES_PORT", "5432"),
        }
    }
    TENANT_GUC_ENABLED = True
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",
            "OPTIONS": {"init_command": "PRAGMA foreign_keys=ON;"},
        }
    }
    TENANT_GUC_ENABLED = False

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_URL = "memory://"

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# ── The adapters are pinned, not inherited ────────────────────────────────
# base.py calls load_dotenv(BASE_DIR / ".env"), so a developer who configures
# a live adapter for a demonstration would otherwise have the suite inherit it:
# 645 tests against real registries, a real browser and a real mailbox, which
# is slow, non-deterministic, and sends mail from a test run. The suite asserts
# on mock values by design, so the mocks are stated here rather than defaulted
# to — the same reasoning as MASTER_ENCRYPTION_KEY and PASSWORD_HASHERS above.
#
# A test that wants a live or unavailable implementation overrides it itself
# with @override_settings and adapters.base.reset_adapter_cache().
FEED_PROVIDER = "adapters.feeds.mock.MockFeedProvider"
CAPTURE_PROVIDER = "adapters.capture.mock.MockCaptureProvider"
LLM_PROVIDER = "adapters.llm.mock.MockLLMProvider"
MAIL_TRANSPORT = "adapters.mail.mock.MockMailTransport"

# Nor the mail credentials, the sandbox redirect or the cost controls: a value
# tuned for a demonstration is not a value the suite should assert against.
SMTP_HOST = SMTP_USER = SMTP_PASSWORD = ""  # noqa: F405
IMAP_HOST = IMAP_USER = IMAP_PASSWORD = ""  # noqa: F405
MAIL_SANDBOX_REDIRECT = ""
MAIL_SENDING_DOMAIN = ""
PERMUTATION_CAP = 3000
RDAP_BUDGET_PER_MINUTE = 60
PUBLIC_APP_URL = "http://localhost:3000"
DEV_AUTH_BYPASS = False

# Fast hashing: the suite creates a great many users and Argon2 is slow by
# design. The production hasher list is asserted in a settings test.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

MASTER_ENCRYPTION_KEY = "R8mPgw0G8vCSGCyeZfP1XonN9eXDWleKe9EDgVTCT70="

LOGGING["root"]["level"] = "CRITICAL"  # noqa: F405
