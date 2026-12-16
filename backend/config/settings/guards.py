"""Boot-time refusals for a deployment module.

Each check here guards a misconfiguration that is **silent**: the process
starts, serves traffic, and is wrong. A missing ``DJANGO_SECRET_KEY`` falls
back to a key published in this repository and every session cookie signed
with it is forgeable. ``DEV_AUTH_BYPASS`` left on turns an unauthenticated
request into a seeded operator. An unset ``PUBLIC_APP_URL`` sends password
resets whose link resolves against the recipient's mail provider.

None of those raise on their own, which is the whole argument for raising here.
The cost is a deployment that will not start until its environment is right,
and that is the intended trade.

Read from ``os.environ`` rather than from the settings module: ``django.conf``
is not configured while a settings module is still executing, and passing a
dozen values in would put the list of what is checked in two places.
``base.py`` has already called ``load_dotenv``, so a ``.env`` file is visible
here too.
"""

from __future__ import annotations

import os

from .base import INSECURE_DEV_SECRET_KEY


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def assert_production_safe() -> None:
    """Refuse to boot on a configuration that is unsafe rather than merely wrong."""
    problems: list[str] = []

    secret = os.environ.get("DJANGO_SECRET_KEY", "").strip()
    if not secret or secret == INSECURE_DEV_SECRET_KEY:
        problems.append(
            "DJANGO_SECRET_KEY is unset or still the development default. That "
            "key is in version control, so every session cookie and signed "
            "token this process issues would be forgeable by anyone holding a "
            "checkout."
        )

    if _truthy(os.environ.get("DEV_AUTH_BYPASS")):
        problems.append(
            "DEV_AUTH_BYPASS is on. It mints a real session for a seeded "
            "account with no password and no second factor. apps.accounts."
            "services.dev_sign_in also requires DEBUG, so this would not in "
            "fact open the door — but a deployment that asks for it is "
            "configured from the wrong file, and the next variable may not "
            "have a second guard behind it."
        )

    if not os.environ.get("MASTER_ENCRYPTION_KEY", "").strip():
        problems.append(
            "MASTER_ENCRYPTION_KEY is unset. Per-tenant data encryption keys "
            "are wrapped under it (DEV-01); without it no tenant key can be "
            "unwrapped and no evidence can be read or written."
        )

    public_url = os.environ.get("PUBLIC_APP_URL", "").strip()
    if not public_url:
        problems.append(
            "PUBLIC_APP_URL is unset. Every outbound email carries an absolute "
            "link built from it — password resets, invitations, escalation "
            "decision links — and a relative path in an email is not a link."
        )
    elif public_url.startswith(("http://localhost", "http://127.0.0.1")):
        problems.append(
            f"PUBLIC_APP_URL is {public_url!r}, which is this machine. Links in "
            "email would point the recipient at their own computer."
        )

    if problems:
        raise RuntimeError(
            "Refusing to start. "
            + f"{len(problems)} deployment setting(s) are unsafe:\n\n  - "
            + "\n\n  - ".join(problems)
        )
