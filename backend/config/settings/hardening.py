"""Transport, cookie and browser hardening shared by every deployment module.

Extracted because there are now two of them — ``prod.py`` (the VPS target, with
PostgreSQL row-level security and Redis) and ``pythonanywhere.py`` (a
constrained shared host) — and the second cannot inherit the first. ``prod.py``
builds its ``DATABASES`` from required ``POSTGRES_*`` variables and refuses at
import time if the application and migrator roles are the same; a host that
offers one database role per database can therefore never import it, however
much it overrides afterwards.

So the hardening lives here rather than being copied. What is *not* here is
anything a deployment genuinely differs on: the database, the cache, whether a
worker exists, and which adapters are real.

Import with ``from .hardening import *`` after ``from .base import *``.
"""

from __future__ import annotations

from .base import env_bool, env_int

# ── Transport and browser hardening (NFR-SEC) ─────────────────────────────

DEBUG = False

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
