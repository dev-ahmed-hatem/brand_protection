"""Quota resolution, and the usage registry behind the quota screen.

Resolution is pure: an effective limit is the most recent override for that
limit if one exists, otherwise the package value (FR-QTA-02). Nothing here
counts anything, which keeps this module free of dependencies on the modules
whose rows are being counted.

Counting is inverted instead. FR-QTA-06 needs current usage against every
limit on one screen, and the rows live in ``assets`` and ``takedown`` — so
those modules *register* a counter here when they start up, rather than this
module reaching into their models. The dependency therefore points inwards,
module boundaries stay intact (Architecture §2.1), and there is no import
cycle between quota enforcement and the things it counts.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from apps.common.enums import CADENCE_MINUTES
from apps.common.errors import QuotaExceeded

from .models import UNLIMITED, LimitName, PackageOverride, Tenant

#: limit_name -> callable(tenant) -> current usage
UsageCounter = Callable[[Tenant], int]
_usage_counters: dict[str, UsageCounter] = {}


def register_usage(limit_name: str, counter: UsageCounter) -> None:
    """Called from an AppConfig.ready() by the module that owns the rows."""
    _usage_counters[limit_name] = counter


def usage_for(tenant: Tenant, limit_name: str) -> int | None:
    counter = _usage_counters.get(limit_name)
    return counter(tenant) if counter else None


# ── Resolution ────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class EffectiveLimit:
    limit_name: str
    package_value: str
    effective_value: str
    overridden: bool

    @property
    def is_unlimited(self) -> bool:
        return self.effective_value == UNLIMITED

    def as_int(self) -> int | None:
        """The numeric limit, or None when unlimited."""
        if self.is_unlimited:
            return None
        try:
            return int(self.effective_value)
        except ValueError:
            return None


def latest_override(tenant: Tenant, limit_name: str) -> PackageOverride | None:
    """The override in force. Ordered by sequence, not by timestamp.

    Two overrides can share a ``changed_at`` on a coarse clock, and "which
    one is in force" must have exactly one answer.
    """
    return (
        PackageOverride.objects.filter(tenant=tenant, limit_name=limit_name)
        .order_by("-sequence")
        .first()
    )


def effective_limit(tenant: Tenant, limit_name: str) -> EffectiveLimit:
    package_value = tenant.package.limit(limit_name) or ""
    override = latest_override(tenant, limit_name)
    return EffectiveLimit(
        limit_name=limit_name,
        package_value=package_value,
        effective_value=override.new_value if override else package_value,
        overridden=override is not None,
    )


def all_effective_limits(tenant: Tenant) -> list[EffectiveLimit]:
    return [effective_limit(tenant, name) for name in LimitName.values]


# ── Enforcement (FR-QTA-04, FR-QTA-05) ────────────────────────────────────


def enforce_count_limit(tenant: Tenant, limit_name: str, *, adding: int = 1) -> None:
    """Refuse a write that would take a counted limit past its ceiling.

    The message names the limit and both numbers, because AC-M1-09 asks for a
    refusal that is clear enough to act on — "quota exceeded" alone tells an
    operator_admin nothing about which override to apply.
    """
    limit = effective_limit(tenant, limit_name)
    ceiling = limit.as_int()
    if ceiling is None:
        return

    current = usage_for(tenant, limit_name)
    if current is None:
        return

    if current + adding > ceiling:
        label = LimitName(limit_name).label
        raise QuotaExceeded(
            f"{label} limit reached for {tenant.name}: {current} of {ceiling} "
            f"in use, and this would add {adding}. An operator administrator "
            f"can raise the limit with a recorded override.",
            message_ar=(
                f"تم الوصول إلى الحد المسموح ({label}) للعميل {tenant.name_ar or tenant.name}: "
                f"{current} من {ceiling}. يمكن لمسؤول التشغيل رفع الحد بتسجيل استثناء."
            ),
            field=limit_name,
            detail={
                "limitName": limit_name,
                "limit": ceiling,
                "used": current,
                "requested": adding,
                "overridden": limit.overridden,
            },
        )


def minimum_interval_minutes(tenant: Tenant) -> int:
    """The fastest cadence the tenant's package permits (FR-SCH-03)."""
    limit = effective_limit(tenant, LimitName.INTERVAL)
    return CADENCE_MINUTES.get(limit.effective_value, CADENCE_MINUTES["daily"])


def enforce_cadence_allowed(tenant: Tenant, cadence: str) -> None:
    """FR-SCH-03 — effective cadence may never beat the package minimum.

    An override on the ``interval`` limit is the sanctioned way past this,
    and because :func:`effective_limit` already accounts for overrides, a
    recorded one lifts the restriction without a special case here.
    """
    requested = CADENCE_MINUTES.get(cadence)
    if requested is None:
        return

    floor = minimum_interval_minutes(tenant)
    if requested < floor:
        limit = effective_limit(tenant, LimitName.INTERVAL)
        raise QuotaExceeded(
            f"A cadence of {cadence} is faster than the minimum scan interval "
            f"of {limit.effective_value} allowed by the {tenant.package.name} "
            f"package. Record a quota override to permit it.",
            message_ar=(
                f"وتيرة الفحص ({cadence}) أسرع من الحد الأدنى المسموح "
                f"({limit.effective_value}) في باقة "
                f"{tenant.package.name_ar or tenant.package.name}."
            ),
            field="cadence",
            detail={
                "requested": cadence,
                "minimum": limit.effective_value,
                "overridden": limit.overridden,
            },
        )
