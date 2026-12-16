"""PythonAnywhere: the API only, with the collection half honestly on mock.

This module exists so the platform can be *hosted* while the real home is being
procured. It is not a second production target of equal standing, and the
reason is worth stating where somebody will read it before promising a client a
demonstration on it.

**Three things cannot work here, and they are the three that make the product
real.**

* **Page capture and PDF reports.** ``adapters.capture.live`` drives Chromium
  through Playwright. There is no system Chromium on a PythonAnywhere web
  worker and no way to install one. ``CAPTURE_PROVIDER`` therefore stays on the
  mock, which has no ``render_pdf``, so a generated report stores HTML under
  the ``pdf`` format with a content type that says so
  (``apps.reporting.services._render_pdf``). The hash, the size, the download
  path and the version chain are all still real; the conversion is not.
* **Live collection and enrichment.** A free account's outbound traffic goes
  through a proxy allowlist, so RDAP and certificate-transparency requests do
  not leave; ``dnspython`` cannot reach UDP/53 at all; and the TLS inspector
  opens a raw socket to port 443. A paid tier lifts the HTTP restriction but
  not the other two. ``FEED_PROVIDER`` therefore stays on the mock unless the
  environment overrides it deliberately.
* **PostgreSQL row-level security.** ``prod.py`` connects as a role that does
  not own the tables, which is layer 2 of the tenancy control (Architecture
  §5); PythonAnywhere issues one role per database, so that separation cannot
  exist. Isolation here rests entirely on the application-layer scoping in
  ``apps.common.scoping``, which is the same code the test suite exercises —
  but a passing suite does not prove a policy that is not installed.

What *does* work: the whole domain, both gateways, real SMTP and IMAP mail,
and a real language model. Those need outbound HTTPS and nothing else, and a
paid tier gives them.

**No Celery worker and no beat.** Tasks run inline in the web process
(``CELERY_TASK_ALWAYS_EAGER``), and the periodic work is driven by
``manage.py run_due_jobs`` from the Scheduled Tasks page rather than by a
scheduler process. See the deployment runbook.

This module inherits ``base`` and ``hardening`` rather than ``prod``: ``prod``
builds its database configuration from required ``POSTGRES_*`` variables and
refuses at import time when the application and migrator roles match, so a
single-role host can never import it however much it overrides afterwards.
"""

from __future__ import annotations

import logging

from .base import *  # noqa: F403
from .base import BASE_DIR, env, env_list
from .guards import assert_production_safe
from .hardening import *  # noqa: F403

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "")

# ── Database ──────────────────────────────────────────────────────────────
# SQLite by default: it needs no service, no second role and no password, and
# on a single web worker it is adequate for a pilot. MySQL is offered on every
# tier and PostgreSQL on paid ones; either is reached by setting PA_DB_ENGINE
# and the usual variables. Whichever is chosen, there is one role, so
# TENANT_GUC_ENABLED stays off and the RLS migrations remain no-ops
# (apps.common.db.PostgresOnly).

_DB_ENGINE = env("PA_DB_ENGINE", "sqlite")

if _DB_ENGINE == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": env("SQLITE_PATH", str(BASE_DIR / "production.sqlite3")),
            "OPTIONS": {
                # Every request is wrapped in a transaction by
                # PrincipalContextMiddleware and SESSION_SAVE_EVERY_REQUEST
                # writes on each one, so without WAL a read contends with the
                # write in front of it hard enough to see "database is locked".
                "init_command": "PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;",
                "transaction_mode": "IMMEDIATE",
                "timeout": 30,
            },
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": f"django.db.backends.{_DB_ENGINE}",
            "NAME": env("DB_NAME"),
            "USER": env("DB_USER"),
            "PASSWORD": env("DB_PASSWORD"),
            "HOST": env("DB_HOST", "localhost"),
            "PORT": env("DB_PORT", ""),
            "CONN_MAX_AGE": 0,
        }
    }

TENANT_GUC_ENABLED = False

# ── No worker, no broker ──────────────────────────────────────────────────
# Inline execution, so every call site behaves identically to a queued one and
# only the transport differs. The periodic work has no scheduler at all here —
# `manage.py run_due_jobs` is driven from the Scheduled Tasks page.

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = False  # a failed job must not fail the request
CELERY_BROKER_URL = env("CELERY_BROKER_URL", "memory://")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", "cache+memory://")

# The database cache from base.py is the right one here: there is no Redis, and
# the scan lock and the RDAP budget both have to be shared between the web
# worker and whatever the scheduler starts. Run `manage.py createcachetable`
# once after the first migrate.

MASTER_ENCRYPTION_KEY = env("MASTER_ENCRYPTION_KEY")

# ── Adapters: what is honest to run here ──────────────────────────────────
# Mail and the language model need outbound HTTPS and nothing else, so they
# are left at whatever the environment configures — which on a paid tier can be
# the live implementations. Capture and collection cannot work (see the module
# docstring) and are pinned to the mock unless someone overrides them
# knowingly. The mock reports `synthetic=True` and the health screen names the
# class, so a demonstration is never mistaken for a live capture.

CAPTURE_PROVIDER = env("CAPTURE_PROVIDER", "adapters.capture.mock.MockCaptureProvider")
FEED_PROVIDER = env("FEED_PROVIDER", "adapters.feeds.mock.MockFeedProvider")
LLM_PROVIDER = env("LLM_PROVIDER", "adapters.llm.live.HttpLLMProvider")
MAIL_TRANSPORT = env("MAIL_TRANSPORT", "adapters.mail.live.SmtpImapMailTransport")

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", "")

# The frontend is served from another origin here — PythonAnywhere runs WSGI
# and cannot run the Next.js server — so the session cookie has to survive a
# cross-site request. SameSite=None requires Secure, which hardening.py sets.
SESSION_COOKIE_SAMESITE = env("SESSION_COOKIE_SAMESITE", "None")
CSRF_COOKIE_SAMESITE = env("CSRF_COOKIE_SAMESITE", "None")

assert_production_safe()

if ".mock." in CAPTURE_PROVIDER or ".mock." in FEED_PROVIDER:
    logging.getLogger(__name__).warning(
        "Running with mock adapters: capture=%s feeds=%s. Page captures, PDF "
        "reports and live collection are synthetic on this host.",
        CAPTURE_PROVIDER.rsplit(".", 1)[-1],
        FEED_PROVIDER.rsplit(".", 1)[-1],
    )

if not ALLOWED_HOSTS:
    raise RuntimeError(
        "DJANGO_ALLOWED_HOSTS is empty, so Django will refuse every request "
        "with a 400 that looks nothing like a configuration problem. Set it to "
        "the domain serving this app, e.g. 'yourname.pythonanywhere.com'."
    )
