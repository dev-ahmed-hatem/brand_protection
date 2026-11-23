from __future__ import annotations

from django.apps import AppConfig


class AssetsConfig(AppConfig):
    name = "apps.assets"
    label = "assets"

    def ready(self) -> None:
        """Register this module's quota counters with the tenancy registry.

        The dependency points this way on purpose: tenancy resolves limits and
        does not know what an asset is, and assets knows how to count its own
        rows. See the note at the top of apps/tenancy/quotas.py.
        """
        from apps.tenancy.models import LimitName
        from apps.tenancy.quotas import register_usage

        from .services import DOMAIN_LIKE, HANDLE_LIKE, count_assets

        register_usage(LimitName.DOMAINS, lambda t: count_assets(t, kinds=DOMAIN_LIKE))
        register_usage(LimitName.HANDLES, lambda t: count_assets(t, kinds=HANDLE_LIKE))
