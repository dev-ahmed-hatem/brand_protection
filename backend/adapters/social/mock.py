"""Synthetic social, app-store and marketplace results.

Deterministic, like every mock here: the same brand term produces the same
impersonators, with the same follower counts and the same creation dates, on
every run and every machine. That is what lets the test suite assert on values
and ``seed_demo`` build a demonstration whose scores are reproducible.

Two things it deliberately does *not* do, both of which the live provider does:

**It does not pretend every platform is reachable.** Coverage is reported from
the same :meth:`capabilities` shape as the live provider, with the platforms
that need a credential marked as needing one — because a mock that showed full
coverage would make the capability matrix (FR-SOC-08) untestable, and that
matrix exists precisely so partial coverage is visible.

**It does not invent handles for real brands.** The feed mock's hard-coded
Saudi-brand list (``adapters/feeds/mock.py``) produces plausible look-alikes of
companies that exist, which has to be explained every time somebody sees the
demonstration. Here the shapes are derived from whatever term is passed, so a
fictional tenant yields fictional impersonators and a real one yields handles
that are obviously generated.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.utils import timezone

from adapters.base import AdapterHealth, MockCallLog, rng_for, seed_for
from adapters.social.base import BaseSocialProvider, ProfileBatch, ProfileRecord

#: Affix shapes, mirroring the ones apps.detection.handles ranks highest, so a
#: mock-built demonstration shows the kinds of handle the real thing finds.
_SHAPES: tuple[tuple[str, str], ...] = (
    ("{stem}_official", "Official"),
    ("{stem}.support", "Support"),
    ("{stem}ksa", "KSA"),
    ("{stem}_care", "Customer Care"),
    ("official{stem}", "Official Page"),
    ("{stem}2026", ""),
)

#: Which platforms the mock answers about. Chosen to exercise both halves of
#: the pipeline: two that the live provider can genuinely search, and three it
#: can only reach through a scoped web search.
_SEARCHABLE: tuple[str, ...] = ("youtube", "app_store")
_WEB_ONLY: tuple[str, ...] = ("instagram", "facebook", "tiktok")

_URL: dict[str, str] = {
    "instagram": "https://www.instagram.com/{handle}/",
    "facebook": "https://www.facebook.com/{handle}",
    "tiktok": "https://www.tiktok.com/@{handle}",
    "youtube": "https://www.youtube.com/@{handle}",
    "app_store": "https://apps.apple.com/sa/app/{handle}/id{account}",
}


class MockSocialProvider(BaseSocialProvider):
    """Synthetic impersonating profiles, listings and sellers."""

    name = "mock-social"
    synthetic = True

    def __init__(self) -> None:
        self.log = MockCallLog()

    def health(self) -> AdapterHealth:
        return AdapterHealth(
            name=self.name,
            # Honest about what it is, like every other mock: a green dot here
            # would sit next to a connector that is not built.
            status="degraded",
            detail="Synthetic data — no social connector is configured",
            detail_ar="بيانات اصطناعية — لا يوجد اتصال بمنصات التواصل",
            last_success_at=timezone.now(),
            synthetic=True,
        )

    # ── Collection ────────────────────────────────────────────────────────

    def search_profiles(
        self, term: str, *, platforms: tuple[str, ...] = (), limit: int = 25
    ) -> ProfileBatch:
        self.log.record("search_profiles", term=term, platforms=platforms, limit=limit)

        stem = "".join(c for c in (term or "").lower() if c.isalnum())
        if not stem:
            return ProfileBatch()

        wanted = tuple(platforms) or (*_SEARCHABLE, *_WEB_ONLY)
        records: list[ProfileRecord] = []

        for platform in wanted:
            if platform not in _URL:
                continue
            for shape, suffix in _SHAPES:
                handle = shape.format(stem=stem)
                rng = rng_for("social", platform, handle)
                # Not every shape is taken. 45% keeps a scan's funnel visible —
                # a source that returned a hit for every candidate would make
                # the rejection counts meaningless.
                if rng.random() > 0.45:
                    continue
                records.append(self._record(platform, handle, term, suffix))
                if len(records) >= limit:
                    break
            if len(records) >= limit:
                break

        return ProfileBatch(
            records=tuple(records),
            partial=False,
            notes={p: "synthetic" for p in wanted if p in _URL},
            sources=("mock-social",),
        )

    def lookup_profile(self, platform: str, handle: str) -> ProfileRecord | None:
        self.log.record("lookup_profile", platform=platform, handle=handle)
        if platform not in _URL:
            return None
        # Deterministically, about a third of generated handles are taken.
        if rng_for("social-lookup", platform, handle).random() > 0.33:
            return None
        return self._record(platform, handle, handle, "")

    def _record(
        self, platform: str, handle: str, term: str, suffix: str
    ) -> ProfileRecord:
        rng = rng_for("social", platform, handle)
        account = seed_for("social-id", platform, handle) % 10**10
        display = f"{term.title()}{f' {suffix}' if suffix else ''}"
        created = timezone.now() - timedelta(days=int(rng.triangular(1, 1400, 90)))

        return ProfileRecord(
            platform=platform,
            handle=handle,
            account_id=str(account),
            display_name=display,
            profile_url=_URL[platform].format(handle=handle, account=account),
            avatar_url=f"https://example.invalid/avatar/{account}.png",
            bio=(
                f"Official account of {term.title()}. "
                "Customer care — send us a direct message."
            ),
            followers=int(rng.triangular(12, 90_000, 1_400)),
            posts=int(rng.triangular(0, 900, 40)),
            # Verification is unknown far more often than it is true, because
            # most sources do not report it at all.
            verified=True if rng.random() < 0.06 else (False if rng.random() < 0.5 else None),
            created_at=created,
            discovered_via="search" if platform in _SEARCHABLE else "websearch",
            source=self.name,
            raw={"synthetic": True},
        )

    # ── Reporting ─────────────────────────────────────────────────────────

    def capabilities(self) -> dict[str, dict[str, Any]]:
        """The same shape the live provider reports, with the same honesty.

        Platforms the live provider can only reach with a credential are marked
        as needing one here too. A mock that claimed full coverage would make
        FR-SOC-08 impossible to test, and the whole purpose of that matrix is
        that a client is told what is *not* watched.
        """
        matrix: dict[str, dict[str, Any]] = {}
        for platform in _SEARCHABLE:
            matrix[platform] = {
                "search": True, "lookup": True, "sources": [self.name],
                "missing": [], "covered": True,
            }
        for platform in _WEB_ONLY:
            matrix[platform] = {
                "search": True, "lookup": False, "sources": [self.name],
                "missing": [], "covered": True,
            }
        for platform, missing in (
            ("x", ["X_BEARER_TOKEN"]),
            ("linkedin", ["WEB_SEARCH_API_KEY"]),
            ("telegram", []),
            ("snapchat", []),
            ("google_play", ["WEB_SEARCH_API_KEY"]),
            ("marketplace", ["WEB_SEARCH_API_KEY"]),
        ):
            matrix[platform] = {
                "search": False, "lookup": False, "sources": [],
                "missing": missing, "covered": False,
            }
        return matrix


class UnavailableSocialProvider(BaseSocialProvider):
    """Always refuses. For testing FR-SCH-06 deferral on the social path.

    The counterpart of ``UnavailableFeedProvider``: a scan has to carry on and
    record a deferral when a connector is down, and the only way to test that is
    an implementation that is reliably down.
    """

    name = "unavailable-social"
    synthetic = True

    def health(self) -> AdapterHealth:
        return AdapterHealth(
            name=self.name,
            status="unavailable",
            detail="Deliberately unavailable",
            detail_ar="غير متاح عمداً",
            synthetic=True,
        )

    def search_profiles(
        self, term: str, *, platforms: tuple[str, ...] = (), limit: int = 25
    ) -> ProfileBatch:
        from adapters.base import AdapterUnavailable

        raise AdapterUnavailable(self.name, "deliberately unavailable")

    def lookup_profile(self, platform: str, handle: str) -> ProfileRecord | None:
        from adapters.base import AdapterUnavailable

        raise AdapterUnavailable(self.name, "deliberately unavailable")

    def capabilities(self) -> dict[str, dict[str, Any]]:
        return {}
