from __future__ import annotations

from django.apps import AppConfig


class CommonConfig(AppConfig):
    name = "apps.common"
    label = "common"
    verbose_name = "Common"

    def ready(self) -> None:
        """Keep the PostgreSQL session GUC in step with the bound principal.

        Registered here rather than imported directly by ``context.py`` so the
        context module keeps no dependency on the database layer — it has to
        be importable from a Celery worker, a management command and a test
        before any connection exists.
        """
        from .context import register_principal_listener
        from .db import sync_principal_to_session

        register_principal_listener(sync_principal_to_session)
