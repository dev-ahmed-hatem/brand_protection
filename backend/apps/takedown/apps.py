from __future__ import annotations

from django.apps import AppConfig


class TakedownConfig(AppConfig):
    name = "apps.takedown"
    label = "takedown"

    def ready(self) -> None:
        """Register the monthly takedown-allowance counter (FR-QTA-06)."""
        from apps.tenancy.models import LimitName
        from apps.tenancy.quotas import register_usage

        from .services import count_submitted_this_month

        register_usage(LimitName.TAKEDOWNS, count_submitted_this_month)
