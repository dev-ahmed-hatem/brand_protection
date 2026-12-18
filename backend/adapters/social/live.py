"""Real social, app-store and marketplace collection.

One provider composed of six sources, because there is no single way in. The
grouping below is the architecture, and it follows from what the platforms
actually offer rather than from how we would prefer to organise it:

**Native search — the platform's own index, by name.** Only two exist.
:class:`_YouTube` uses the Data API v3, which genuinely searches channels by
brand name for the price of a free API key. :class:`_AppStore` uses the iTunes
Search API, which needs no key at all. These two return real results on the day
they are switched on, with no approval to wait for, which is why they are first.

**Scoped web search — a search engine, asked about one platform.**
:class:`_WebSearch` is the only route to Facebook Pages, TikTok, LinkedIn and
Google Play, all of which removed or never offered a public search. The query is
``site:instagram.com "stc pay"`` against Brave, Google Programmable Search or
Bing — an official API, used for what it is for. This is emphatically *not*
scraping: nothing retrieves an authenticated platform surface, and FR-SOC-01's
prohibition is on the latter.

**Handle lookup — ask about exactly one name.** :class:`_InstagramGraph` and
:class:`_X` can confirm a handle they are given but cannot propose one, so they
are only useful downstream of ``apps.detection.handles``. Both need credentials
that may never arrive — Meta business verification takes four to eight weeks and
can be refused (RISK-02); X's user lookup is behind a paid tier — so both report
``not_configured`` until they have them, and never pretend to have looked.

**Public page probe.** :class:`_Probe` retrieves a canonical public profile URL
and reads the response code. It is the weakest source and the honest one: on
Instagram and Facebook a logged-out client gets a login wall, so the probe
cannot tell a handle that does not exist from one that does, and it returns
:data:`~adapters.social.base.UNKNOWN` rather than guessing. Marking a real
impersonator as clear is the one error this platform must not make.

**Every source reports its own health and its own missing variable.** A client
who is told they have social monitoring, and has in fact only got YouTube, has
been misled by software rather than by a person, which is worse. That is what
:meth:`LiveSocialProvider.capabilities` is for (FR-SOC-08).
"""

from __future__ import annotations

import hashlib
import logging
import re
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlparse

import httpx
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from adapters.base import AdapterHealth, AdapterUnavailable
from adapters.social.base import BaseSocialProvider, ProfileBatch, ProfileRecord

logger = logging.getLogger(__name__)

CACHE_PREFIX = "social"

#: Which platform a result URL belongs to, and how to read the identifier out.
#:
#: Ordered, and the order matters: ``youtube.com/@handle`` and
#: ``youtube.com/channel/UC…`` are both YouTube and only the first carries a
#: handle, so the more specific pattern is tried first.
#:
#: The third element is whether the captured value is a *handle* — case
#: insensitive, and folded to lowercase so the same account written two ways is
#: one identity — or an *opaque id*, which must be preserved exactly. A YouTube
#: channel id is base64-ish and case-significant: lowercasing ``UCabc`` yields a
#: string that resolves to nothing, so the finding would carry an address
#: nobody can open.
_URL_PATTERNS: tuple[tuple[str, re.Pattern[str], bool], ...] = (
    ("instagram", re.compile(r"^(?:www\.)?instagram\.com/([^/?#]+)", re.I), True),
    ("facebook", re.compile(
        r"^(?:www\.|web\.|m\.)?facebook\.com/(?!(?:pages|groups)/)([^/?#]+)", re.I
    ), True),
    ("facebook", re.compile(
        r"^(?:www\.|web\.|m\.)?facebook\.com/pages/[^/]+/(\d+)", re.I
    ), False),
    ("x", re.compile(
        r"^(?:www\.)?(?:twitter|x)\.com/(?!(?:i|intent|share)/)([^/?#]+)", re.I
    ), True),
    ("tiktok", re.compile(r"^(?:www\.)?tiktok\.com/@([^/?#]+)", re.I), True),
    ("youtube", re.compile(r"^(?:www\.|m\.)?youtube\.com/@([^/?#]+)", re.I), True),
    ("youtube", re.compile(
        r"^(?:www\.|m\.)?youtube\.com/(?:c|user|channel)/([^/?#]+)", re.I
    ), False),
    ("linkedin", re.compile(
        r"^(?:[a-z]{2}\.)?(?:www\.)?linkedin\.com/(?:company|in|school)/([^/?#]+)", re.I
    ), True),
    ("telegram", re.compile(r"^(?:www\.)?t\.me/(?!(?:s|joinchat)/)([^/?#]+)", re.I), True),
    ("snapchat", re.compile(r"^(?:www\.)?snapchat\.com/add/([^/?#]+)", re.I), True),
    ("google_play", re.compile(
        r"^play\.google\.com/store/apps/details\?id=([^&#]+)", re.I
    ), False),
    ("app_store", re.compile(r"^apps\.apple\.com/[^/]+/app/[^/]+/id(\d+)", re.I), False),
)

#: The host each platform is searched within, for a ``site:`` query.
_SITE_FOR: dict[str, str] = {
    "instagram": "instagram.com",
    "facebook": "facebook.com",
    "x": "x.com",
    "tiktok": "tiktok.com",
    "youtube": "youtube.com",
    "linkedin": "linkedin.com",
    "telegram": "t.me",
    "snapchat": "snapchat.com",
    "google_play": "play.google.com/store/apps",
    "marketplace": "",  # set per deployment; see WEB_SEARCH_MARKETPLACE_SITES
}


def _key(*parts: object) -> str:
    """A cache key with the variable parts hashed.

    A brand term and a search query both go into these keys, and both carry
    spaces and quotation marks — ``site:instagram.com "STC Pay"``. Django warns
    about that because memcached rejects such keys outright, and this cache
    backend is a deployment choice (locmem in development, the database on a
    constrained host, Redis in production), so a key that works on one and
    silently fails on another is a bug waiting for a deploy.

    Hashed rather than escaped: the parts can be arbitrarily long, and a key
    length limit is the other thing memcached enforces.
    """
    material = "\x1f".join(str(p) for p in parts)
    digest = hashlib.sha256(material.encode()).hexdigest()[:32]
    return f"{CACHE_PREFIX}:{digest}"


def _platform_of(url: str) -> tuple[str, str]:
    """``(platform, handle)`` for a result URL, or ``("", "")``."""
    if not url:
        return "", ""
    parsed = urlparse(url if "://" in url else f"https://{url}")
    target = f"{parsed.netloc}{parsed.path}"
    if parsed.query:
        target = f"{target}?{parsed.query}"
    for platform, pattern, is_handle in _URL_PATTERNS:
        match = pattern.match(target)
        if not match:
            continue
        found = (match.group(1) or "").strip("/")
        if is_handle:
            found = found.lower()
        # Platform paths that are not accounts at all.
        if found.lower() in {
            "p", "reel", "reels", "explore", "stories", "watch", "help",
            "about", "privacy", "legal", "login", "share",
        }:
            return "", ""
        return platform, found
    return "", ""


def _parse_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _as_int(value: object) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


# ── Sources ───────────────────────────────────────────────────────────────


class _Source:
    """One way in. Named, self-describing about what it needs and can do."""

    key = "source"
    #: Platforms this source can answer about.
    platforms: tuple[str, ...] = ()
    #: Environment variables without which it cannot run.
    requires: tuple[str, ...] = ()
    can_search = False
    can_lookup = False

    def __init__(self, client: httpx.Client) -> None:
        self.client = client

    @property
    def configured(self) -> bool:
        return all(getattr(settings, name, "") for name in self.requires)

    @property
    def missing(self) -> tuple[str, ...]:
        return tuple(name for name in self.requires if not getattr(settings, name, ""))

    def _require(self) -> None:
        if not self.configured:
            raise AdapterUnavailable(
                self.key,
                f"{self.key} is not configured: set {', '.join(self.missing)}. "
                "An unconfigured source reports nothing rather than reporting "
                "that it found nothing (FR-API-07).",
            )

    def declines(self, platform: str) -> bool:
        """Whether this source lists a platform it cannot in fact answer for.

        Normally false. True only where a source is listed so that its *reason*
        for refusing is reachable — see :class:`_Probe`.
        """
        return False

    def search(self, term: str, *, platforms: tuple[str, ...], limit: int) -> list[ProfileRecord]:
        return []

    def lookup(self, platform: str, handle: str) -> ProfileRecord | None:
        return None


class _YouTube(_Source):
    """YouTube Data API v3 — a real channel search for the price of a free key.

    ``search.list`` costs 100 quota units against a default daily allowance of
    10,000, which is 100 searches a day. That is the binding constraint, not the
    rate limit, so the result is cached for a day: a brand's impersonators do not
    change between breakfast and lunch, and a second scan that re-spends the
    quota would exhaust it by mid-morning.

    Two calls, not one. ``search.list`` returns channel ids and titles and
    nothing else; the follower count, the creation date and the description —
    which are what FR-SOC-06 requires as evidence and what FR-SOC-07 scores —
    come from ``channels.list``, which costs 1 unit for up to fifty ids.
    """

    key = "youtube"
    platforms = ("youtube",)
    requires = ("YOUTUBE_API_KEY",)
    can_search = True
    can_lookup = True

    _SEARCH = "https://www.googleapis.com/youtube/v3/search"
    _CHANNELS = "https://www.googleapis.com/youtube/v3/channels"

    def search(self, term: str, *, platforms: tuple[str, ...], limit: int) -> list[ProfileRecord]:
        self._require()
        # Cached as records, not as raw JSON: ProfileRecord is a frozen
        # dataclass and pickles cleanly, and re-deriving it would mean keeping
        # the parse and the cache shape in step for no gain.
        cache_key = _key("yt", "search", term.lower(), limit)
        cached = cache.get(cache_key)
        if cached is not None:
            return list(cached)

        response = self.client.get(
            self._SEARCH,
            params={
                "part": "snippet",
                "type": "channel",
                "q": term,
                "maxResults": min(limit, 50),
                "key": settings.YOUTUBE_API_KEY,
            },
        )
        self._raise_for_quota(response)
        items = response.json().get("items") or []

        ids = [
            (item.get("id") or {}).get("channelId")
            for item in items
            if isinstance(item, dict)
        ]
        details = self._channels([i for i in ids if i])

        records = [self._record(detail) for detail in details]
        cache.set(cache_key, records, timeout=settings.SOCIAL_CACHE_TTL)
        return records

    def lookup(self, platform: str, handle: str) -> ProfileRecord | None:
        self._require()
        response = self.client.get(
            self._CHANNELS,
            params={
                "part": "snippet,statistics",
                "forHandle": handle,
                "key": settings.YOUTUBE_API_KEY,
            },
        )
        self._raise_for_quota(response)
        items = response.json().get("items") or []
        return self._record(items[0]) if items else None

    def _channels(self, ids: list[str]) -> list[dict[str, Any]]:
        if not ids:
            return []
        response = self.client.get(
            self._CHANNELS,
            params={
                "part": "snippet,statistics",
                "id": ",".join(ids[:50]),
                "key": settings.YOUTUBE_API_KEY,
            },
        )
        self._raise_for_quota(response)
        return [i for i in (response.json().get("items") or []) if isinstance(i, dict)]

    def _record(self, item: dict[str, Any]) -> ProfileRecord:
        snippet = item.get("snippet") or {}
        stats = item.get("statistics") or {}
        handle = str(snippet.get("customUrl") or "").lstrip("@").lower()
        channel_id = str(item.get("id") or "")
        return ProfileRecord(
            platform="youtube",
            handle=handle or channel_id.lower(),
            account_id=channel_id,
            display_name=str(snippet.get("title") or ""),
            profile_url=(
                f"https://www.youtube.com/@{handle}"
                if handle
                else f"https://www.youtube.com/channel/{channel_id}"
            ),
            avatar_url=str(((snippet.get("thumbnails") or {}).get("high") or {}).get("url") or ""),
            bio=str(snippet.get("description") or ""),
            followers=_as_int(stats.get("subscriberCount")),
            posts=_as_int(stats.get("videoCount")),
            created_at=_parse_datetime(snippet.get("publishedAt")),
            discovered_via="search",
            source=self.key,
            raw={"country": snippet.get("country", ""), "views": stats.get("viewCount", "")},
        )

    def _raise_for_quota(self, response: httpx.Response) -> None:
        if response.status_code == 403:
            raise AdapterUnavailable(
                self.key,
                "YouTube refused the request — a daily quota of 10,000 units is "
                "100 searches, and search.list costs 100 of them. Deferring "
                "(FR-SCH-06).",
            )
        if response.status_code == 429:
            raise AdapterUnavailable(self.key, "YouTube is rate limiting (429). Deferring.")
        response.raise_for_status()


class _AppStore(_Source):
    """Apple's iTunes Search API — a real app search, and it needs no key at all.

    The only source here with neither a credential nor an approval. Its limit is
    about twenty requests a minute, undocumented and enforced by 403, so the
    result is cached and the budget is spent like any other.
    """

    key = "app_store"
    platforms = ("app_store",)
    can_search = True
    can_lookup = True

    _SEARCH = "https://itunes.apple.com/search"
    _LOOKUP = "https://itunes.apple.com/lookup"

    def search(self, term: str, *, platforms: tuple[str, ...], limit: int) -> list[ProfileRecord]:
        response = self.client.get(
            self._SEARCH,
            params={
                "term": term,
                "entity": "software",
                "limit": min(limit, 50),
                "country": settings.APPSTORE_COUNTRY,
            },
        )
        if response.status_code == 403:
            raise AdapterUnavailable(self.key, "The App Store is rate limiting. Deferring.")
        response.raise_for_status()
        return [
            self._record(item)
            for item in (response.json().get("results") or [])
            if isinstance(item, dict)
        ]

    def lookup(self, platform: str, handle: str) -> ProfileRecord | None:
        """``handle`` is a bundle id or a numeric track id, not a name."""
        field = "id" if handle.isdigit() else "bundleId"
        response = self.client.get(
            self._LOOKUP, params={field: handle, "country": settings.APPSTORE_COUNTRY}
        )
        response.raise_for_status()
        results = response.json().get("results") or []
        return self._record(results[0]) if results else None

    def _record(self, item: dict[str, Any]) -> ProfileRecord:
        return ProfileRecord(
            platform="app_store",
            handle=str(item.get("bundleId") or item.get("trackId") or "").lower(),
            account_id=str(item.get("trackId") or ""),
            display_name=str(item.get("trackName") or ""),
            profile_url=str(item.get("trackViewUrl") or ""),
            avatar_url=str(item.get("artworkUrl512") or item.get("artworkUrl100") or ""),
            bio=str(item.get("description") or "")[:2000],
            followers=_as_int(item.get("userRatingCount")),
            created_at=_parse_datetime(item.get("releaseDate")),
            discovered_via="search",
            source=self.key,
            raw={
                "seller": item.get("sellerName", ""),
                "developerId": item.get("artistId", ""),
                "bundleId": item.get("bundleId", ""),
                "rating": item.get("averageUserRating", ""),
                "version": item.get("version", ""),
            },
        )


class _WebSearch(_Source):
    """An official web-search API, scoped to one platform with ``site:``.

    The route of last resort, and for four platforms the only route there is.
    Facebook removed Page search from the Graph API; TikTok's search is
    research-gated; LinkedIn is partner-only; Google Play has no search API at
    all. Without this they would be listed as covered and never looked at.

    Three providers, because their free tiers differ by an order of magnitude and
    a deployment should not have to change code to change that: Brave (2,000
    queries a month), Google Programmable Search (100 a day) and Bing. The
    request shape differs; the answer does not — a list of URLs, which
    :func:`_platform_of` turns back into a platform and a handle.

    What it cannot give: follower counts, creation dates, verification. A
    finding from this source carries a real URL and a real title and nothing
    else, which is why the profile is then captured (FR-SOC-06).
    """

    key = "web_search"
    platforms = (
        "instagram", "facebook", "x", "tiktok", "linkedin",
        "telegram", "snapchat", "google_play", "marketplace",
    )
    requires = ("WEB_SEARCH_API_KEY",)
    can_search = True

    _ENDPOINTS = {
        "brave": "https://api.search.brave.com/res/v1/web/search",
        "google": "https://www.googleapis.com/customsearch/v1",
        "bing": "https://api.bing.microsoft.com/v7.0/search",
    }

    def search(self, term: str, *, platforms: tuple[str, ...], limit: int) -> list[ProfileRecord]:
        self._require()
        provider = (settings.WEB_SEARCH_PROVIDER or "brave").lower()
        if provider not in self._ENDPOINTS:
            raise AdapterUnavailable(
                self.key,
                f"WEB_SEARCH_PROVIDER={provider!r} is not one of "
                f"{', '.join(sorted(self._ENDPOINTS))}.",
            )

        wanted = tuple(p for p in (platforms or self.platforms) if p in self.platforms)
        records: list[ProfileRecord] = []
        for platform in wanted:
            for site in self._sites(platform):
                records.extend(
                    self._one(provider, platform, site, term, limit=limit)
                )
        return records

    def _sites(self, platform: str) -> tuple[str, ...]:
        if platform == "marketplace":
            return tuple(settings.WEB_SEARCH_MARKETPLACE_SITES)
        site = _SITE_FOR.get(platform, "")
        return (site,) if site else ()

    def _one(
        self, provider: str, platform: str, site: str, term: str, *, limit: int
    ) -> list[ProfileRecord]:
        query = f'site:{site} "{term}"'
        cached = cache.get(_key("ws", provider, query))
        rows = cached if cached is not None else self._fetch(provider, query, limit)
        if cached is None:
            cache.set(_key("ws", provider, query), rows, timeout=settings.SOCIAL_CACHE_TTL)

        records: list[ProfileRecord] = []
        for url, title, snippet in rows:
            found, handle = _platform_of(url)
            # Trust the URL over the site: filter, which a provider may honour
            # loosely. A result from the wrong platform is not a near miss.
            if not handle or (found != platform and platform != "marketplace"):
                continue
            records.append(
                ProfileRecord(
                    platform=found or platform,
                    handle=handle,
                    display_name=title,
                    profile_url=url,
                    bio=snippet[:2000],
                    discovered_via="websearch",
                    source=self.key,
                    raw={"query": query, "engine": provider},
                )
            )
        return records

    def _fetch(self, provider: str, query: str, limit: int) -> list[tuple[str, str, str]]:
        endpoint = self._ENDPOINTS[provider]
        api_key = settings.WEB_SEARCH_API_KEY

        if provider == "brave":
            response = self.client.get(
                endpoint,
                params={"q": query, "count": min(limit, 20)},
                headers={"X-Subscription-Token": api_key, "Accept": "application/json"},
            )
            self._raise_for_limit(response, provider)
            results = (response.json().get("web") or {}).get("results") or []
            return [
                (
                    str(r.get("url") or ""),
                    str(r.get("title") or ""),
                    str(r.get("description") or ""),
                )
                for r in results
                if isinstance(r, dict)
            ]

        if provider == "google":
            if not settings.GOOGLE_PSE_CX:
                raise AdapterUnavailable(
                    self.key,
                    "Google Programmable Search needs a search-engine id as well "
                    "as a key: set GOOGLE_PSE_CX.",
                )
            response = self.client.get(
                endpoint,
                params={
                    "q": query,
                    "key": api_key,
                    "cx": settings.GOOGLE_PSE_CX,
                    "num": min(limit, 10),
                },
            )
            self._raise_for_limit(response, provider)
            return [
                (str(r.get("link") or ""), str(r.get("title") or ""), str(r.get("snippet") or ""))
                for r in (response.json().get("items") or [])
                if isinstance(r, dict)
            ]

        response = self.client.get(
            endpoint,
            params={"q": query, "count": min(limit, 20)},
            headers={"Ocp-Apim-Subscription-Key": api_key},
        )
        self._raise_for_limit(response, provider)
        results = (response.json().get("webPages") or {}).get("value") or []
        return [
            (str(r.get("url") or ""), str(r.get("name") or ""), str(r.get("snippet") or ""))
            for r in results
            if isinstance(r, dict)
        ]

    def _raise_for_limit(self, response: httpx.Response, provider: str) -> None:
        if response.status_code in {401, 403}:
            raise AdapterUnavailable(
                self.key, f"{provider} refused the credential in WEB_SEARCH_API_KEY."
            )
        if response.status_code == 429:
            raise AdapterUnavailable(
                self.key,
                f"{provider} is rate limiting (429) — free tiers are small. "
                "Deferring (FR-SCH-06).",
            )
        response.raise_for_status()


class _InstagramGraph(_Source):
    """Instagram Graph ``business_discovery`` — confirms a handle, cannot find one.

    Needs a Meta app token *and* an Instagram Business account of our own to ask
    through, because the endpoint is shaped as "what does my account see about
    that one" rather than as a search. Meta removed Page search from the Graph
    API and never offered an Instagram equivalent, so no amount of credential
    turns this into a search: it answers about handles somebody else proposed,
    which is what ``apps.detection.handles`` is for.

    Business verification takes four to eight weeks and can be refused
    (RISK-02), so this reports ``not_configured`` until it is granted, and the
    capability matrix says which variable is missing.
    """

    key = "instagram_graph"
    platforms = ("instagram",)
    requires = ("META_APP_TOKEN", "IG_BUSINESS_ACCOUNT_ID")
    can_lookup = True

    _BASE = "https://graph.facebook.com/v21.0"

    def lookup(self, platform: str, handle: str) -> ProfileRecord | None:
        self._require()
        fields = (
            "business_discovery.username("
            + handle
            + "){id,username,name,biography,followers_count,media_count,"
            "profile_picture_url,is_verified}"
        )
        response = self.client.get(
            f"{self._BASE}/{settings.IG_BUSINESS_ACCOUNT_ID}",
            params={"fields": fields, "access_token": settings.META_APP_TOKEN},
        )
        if response.status_code == 400:
            # Meta answers 400 both for "no such user" and for "that user is not
            # a business or creator account", and the two are different facts.
            # Only the first is an absence.
            detail = str((response.json().get("error") or {}).get("message", ""))
            if "does not exist" in detail.lower() or "cannot be found" in detail.lower():
                return None
            raise AdapterUnavailable(self.key, f"Meta refused the lookup: {detail[:200]}")
        if response.status_code == 429:
            raise AdapterUnavailable(self.key, "Meta is rate limiting (429). Deferring.")
        response.raise_for_status()

        found = (response.json().get("business_discovery") or {})
        if not found:
            return None
        username = str(found.get("username") or handle).lower()
        return ProfileRecord(
            platform="instagram",
            handle=username,
            account_id=str(found.get("id") or ""),
            display_name=str(found.get("name") or ""),
            profile_url=f"https://www.instagram.com/{username}/",
            avatar_url=str(found.get("profile_picture_url") or ""),
            bio=str(found.get("biography") or ""),
            followers=_as_int(found.get("followers_count")),
            posts=_as_int(found.get("media_count")),
            verified=bool(found.get("is_verified")) if "is_verified" in found else None,
            discovered_via="lookup",
            source=self.key,
        )


class _X(_Source):
    """X API v2 user lookup. Confirms a handle; the free tier cannot.

    ``GET /2/users/by/username/{handle}`` is not available on the free tier, so
    this needs the paid Basic plan. Stated here rather than discovered at
    runtime, because "it returned nothing" and "we are not paying for this" look
    identical from the outside.
    """

    key = "x"
    platforms = ("x",)
    requires = ("X_BEARER_TOKEN",)
    can_lookup = True

    _BASE = "https://api.twitter.com/2"

    def lookup(self, platform: str, handle: str) -> ProfileRecord | None:
        self._require()
        response = self.client.get(
            f"{self._BASE}/users/by/username/{quote(handle)}",
            params={
                "user.fields": "created_at,description,profile_image_url,"
                "public_metrics,verified,verified_type"
            },
            headers={"Authorization": f"Bearer {settings.X_BEARER_TOKEN}"},
        )
        if response.status_code == 404:
            return None
        if response.status_code in {401, 403}:
            raise AdapterUnavailable(
                self.key,
                "X refused the bearer token. User lookup is not on the free "
                "tier; it needs Basic or above.",
            )
        if response.status_code == 429:
            raise AdapterUnavailable(self.key, "X is rate limiting (429). Deferring.")
        response.raise_for_status()

        data = response.json().get("data") or {}
        if not data:
            return None
        metrics = data.get("public_metrics") or {}
        username = str(data.get("username") or handle).lower()
        return ProfileRecord(
            platform="x",
            handle=username,
            account_id=str(data.get("id") or ""),
            display_name=str(data.get("name") or ""),
            profile_url=f"https://x.com/{username}",
            avatar_url=str(data.get("profile_image_url") or ""),
            bio=str(data.get("description") or ""),
            followers=_as_int(metrics.get("followers_count")),
            posts=_as_int(metrics.get("tweet_count")),
            verified=bool(data.get("verified")) if "verified" in data else None,
            created_at=_parse_datetime(data.get("created_at")),
            discovered_via="lookup",
            source=self.key,
        )


class _Probe(_Source):
    """Retrieve a public profile URL and read the response code.

    The weakest source, kept because for Telegram and TikTok it is the only free
    one, and because confirming a generated handle is cheap compared with
    everything downstream of it.

    Its limit is the point. Instagram and Facebook serve a login wall to a
    logged-out client — 200 for a handle that exists and 200 for one that does
    not — so a probe there cannot distinguish them and must not try. Those two
    raise rather than answer, which routes them to the web-search source
    instead. Reporting "no such account" for an impersonator that exists is the
    one error with no recovery: nobody looks again at a name that came back
    clear.
    """

    key = "probe"
    #: The login-walled three are listed here *on purpose*, even though the
    #: probe cannot answer for them. `lookup_profile` skips any source whose
    #: `platforms` omits the platform, so leaving them out would make the
    #: explanation below unreachable — and an operator asking why Instagram
    #: found nothing would be told only "set META_APP_TOKEN", which is true and
    #: not the whole reason.
    platforms = (
        "tiktok", "telegram", "youtube", "snapchat", "linkedin",
        "instagram", "facebook", "x",
    )
    can_lookup = True

    #: Platforms whose logged-out response carries no information.
    _LOGIN_WALLED = frozenset({"instagram", "facebook", "x"})

    def declines(self, platform: str) -> bool:
        return platform in self._LOGIN_WALLED

    def lookup(self, platform: str, handle: str) -> ProfileRecord | None:
        from apps.detection.handles import profile_url

        if platform in self._LOGIN_WALLED:
            raise AdapterUnavailable(
                self.key,
                f"{platform} serves a login wall to an unauthenticated client, "
                "so a public retrieval cannot tell a handle that exists from one "
                "that does not. Reporting this as 'no such account' would mark a "
                "real impersonator as clear.",
            )

        url = profile_url(platform, handle)
        if not url:
            raise AdapterUnavailable(self.key, f"{platform} has no public profile URL")

        try:
            response = self.client.get(url, follow_redirects=True)
        except httpx.HTTPError as exc:
            raise AdapterUnavailable(self.key, f"{url} was unreachable: {exc}") from exc

        if response.status_code == 404:
            return None
        if response.status_code == 429:
            raise AdapterUnavailable(self.key, f"{platform} is rate limiting (429). Deferring.")
        if response.status_code >= 400:
            raise AdapterUnavailable(
                self.key, f"{url} answered {response.status_code}; treating as unknown"
            )

        body = response.text[:200_000]
        # A platform that answers 200 for everything and says "not found" in the
        # body. Checked narrowly, against the phrasing each platform actually
        # uses, rather than against any sentence containing "not found".
        for marker in ("Couldn't find this account", "User not found", "page isn't available"):
            if marker.lower() in body.lower():
                return None

        return ProfileRecord(
            platform=platform,
            handle=handle,
            display_name=self._title(body),
            profile_url=str(response.url),
            discovered_via="probe",
            source=self.key,
            raw={"status": response.status_code},
        )

    @staticmethod
    def _title(body: str) -> str:
        match = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
        return re.sub(r"\s+", " ", match.group(1)).strip()[:200] if match else ""


# ── The provider ──────────────────────────────────────────────────────────


class LiveSocialProvider(BaseSocialProvider):
    """Real social, app-store and marketplace collection, from six sources.

    One instance per process: adapters are resolved through an ``lru_cache``, so
    the HTTP client and its connection pool are shared across every candidate in
    a scan rather than rebuilt per lookup.
    """

    name = "live-social"
    synthetic = False

    def __init__(self) -> None:
        self._client: httpx.Client | None = None
        self._sources: tuple[_Source, ...] | None = None

    # ── Plumbing ──────────────────────────────────────────────────────────

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                timeout=settings.SOCIAL_HTTP_TIMEOUT,
                follow_redirects=True,
                headers={
                    "User-Agent": settings.FEED_USER_AGENT,
                    "Accept": "application/json, text/html;q=0.8",
                },
            )
        return self._client

    @property
    def sources(self) -> tuple[_Source, ...]:
        if self._sources is None:
            self._sources = (
                _YouTube(self.client),
                _AppStore(self.client),
                _WebSearch(self.client),
                _InstagramGraph(self.client),
                _X(self.client),
                _Probe(self.client),
            )
        return self._sources

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def _spend(self, bucket: str, limit: int) -> None:
        """One unit from a per-minute budget, or defer. Mirrors the feed adapter.

        A fixed window: one counter, one expiry, correct across processes while
        the cache is shared, and the worst case of twice the budget across a
        boundary is inside every one of these services' tolerance.
        """
        if limit <= 0:
            return
        window = int(time.time() // 60)
        key = _key("budget", bucket, window)
        try:
            cache.add(key, 0, timeout=120)
            used = cache.incr(key)
        except ValueError:
            used = 1
        if used > limit:
            raise AdapterUnavailable(
                self.name,
                f"The per-minute budget for {bucket} is spent "
                f"({limit}/minute). Deferring the rest (FR-SCH-06).",
            )

    def _note(self, *, ok: bool, detail: str = "") -> None:
        """Health, recorded so it never costs the work it observes.

        Guarded for the same reason the capture adapter's is: on a deployment
        whose cache is the database, an unguarded write from inside a greenlet
        raises ``SynchronousOnlyOperation`` and takes the scan with it.
        """
        now = timezone.now()
        key, value = (
            (_key("health", "ok"), now)
            if ok
            else (_key("health", "error"), (now, detail[:500]))
        )
        try:
            cache.set(key, value, timeout=None)
        except Exception:  # noqa: BLE001 - health must never break collection
            logger.debug("social health note could not be written", exc_info=True)

    # ── Collection ────────────────────────────────────────────────────────

    def search_profiles(
        self, term: str, *, platforms: tuple[str, ...] = (), limit: int = 25
    ) -> ProfileBatch:
        """Every searchable source, asked once, with the failures named.

        One source failing never ends the pass. A YouTube quota exhausted at
        eleven in the morning must not stop the App Store from answering, and an
        operator reading ``notes`` can tell which of the two happened — which is
        the whole of FR-API-07.
        """
        records: list[ProfileRecord] = []
        notes: dict[str, str] = {}
        answered: list[str] = []
        partial = False

        for source in self.sources:
            if not source.can_search:
                continue
            if platforms and not set(platforms) & set(source.platforms):
                continue

            try:
                self._spend(source.key, settings.SOCIAL_BUDGET_PER_MINUTE)
                found = source.search(term, platforms=platforms, limit=limit)
            except AdapterUnavailable as exc:
                notes[source.key] = exc.detail or str(exc)
                partial = True
                continue
            except httpx.HTTPError as exc:
                notes[source.key] = f"transport error: {exc}"
                partial = True
                self._note(ok=False, detail=f"{source.key}: {exc}")
                continue

            records.extend(found)
            answered.append(source.key)
            notes[source.key] = f"{len(found)} result(s)"

        if answered:
            self._note(ok=True)

        return ProfileBatch(
            records=tuple(self._dedupe(records)),
            partial=partial,
            notes=notes,
            sources=tuple(answered),
        )

    def lookup_profile(self, platform: str, handle: str) -> ProfileRecord | None:
        """One handle, through the best-informed source that can answer.

        Ordered deliberately: a platform API that reports follower counts and a
        creation date is worth more than a probe that reports only existence, so
        the API is asked first and the probe is the fallback. An
        :class:`AdapterUnavailable` from the richer source falls through to the
        poorer one rather than ending the lookup — but if *every* source is
        unavailable it is raised, because an unanswered question must never
        read as a negative answer.
        """
        reasons: list[str] = []
        for source in self.sources:
            if not source.can_lookup or platform not in source.platforms:
                continue
            try:
                self._spend(source.key, settings.SOCIAL_BUDGET_PER_MINUTE)
                found = source.lookup(platform, handle)
            except AdapterUnavailable as exc:
                reasons.append(f"{source.key}: {exc.detail or exc}")
                continue
            except httpx.HTTPError as exc:
                reasons.append(f"{source.key}: {exc}")
                continue
            self._note(ok=True)
            return found

        if reasons:
            raise AdapterUnavailable(
                self.name,
                f"No source could answer for {platform}:{handle} — "
                + "; ".join(reasons[:3]),
            )
        return None

    @staticmethod
    def _dedupe(records: list[ProfileRecord]) -> list[ProfileRecord]:
        """One record per platform and handle, keeping the best-informed.

        The same account legitimately arrives from two sources — a YouTube
        channel found by native search and again by a scoped web search — and
        the native one carries a follower count where the web one carries a
        title. Keeping the richer is not cosmetic: a scoring rule that reads a
        follower count would otherwise fire or not depending on which source
        happened to be listed first.
        """
        best: dict[str, ProfileRecord] = {}
        for record in records:
            if not record.handle:
                continue
            current = best.get(record.identity)
            if current is None or _richness(record) > _richness(current):
                best[record.identity] = record
        return list(best.values())

    # ── Reporting ─────────────────────────────────────────────────────────

    def capabilities(self) -> dict[str, dict[str, Any]]:
        """FR-SOC-08, per platform rather than per source.

        A platform is reachable if *any* source can reach it, so this folds the
        sources together — and records which variable is missing for the ones
        that cannot, because "social monitoring is unavailable" is not an
        actionable sentence and "set YOUTUBE_API_KEY" is.
        """
        matrix: dict[str, dict[str, Any]] = {}
        for source in self.sources:
            for platform in source.platforms:
                entry = matrix.setdefault(
                    platform,
                    {"search": False, "lookup": False, "sources": [], "missing": []},
                )
                # A source that lists a platform it cannot actually answer
                # for does not make that platform covered. The probe lists the
                # login-walled three so its refusal is reachable, and claiming
                # coverage from that would be exactly the misreporting
                # FR-SOC-08 exists to prevent.
                if source.configured and not source.declines(platform):
                    entry["search"] = entry["search"] or source.can_search
                    entry["lookup"] = entry["lookup"] or source.can_lookup
                    entry["sources"].append(source.key)
                else:
                    entry["missing"].extend(
                        name for name in source.missing if name not in entry["missing"]
                    )
        for entry in matrix.values():
            entry["covered"] = entry["search"] or entry["lookup"]
        return matrix

    def health(self) -> AdapterHealth:
        """Reported from the last collection, and from what is configured.

        Three states rather than two, because the difference carries the
        requirement: *not configured* when no source has a credential, *degraded*
        when some platforms are reachable and others are not, and *available*
        only when everything claimed is actually reachable. A single green dot
        over partial coverage is how a client comes to believe they are watched
        on six platforms when they are watched on one.
        """
        configured = [s for s in self.sources if s.configured]
        matrix = self.capabilities()
        covered = sorted(p for p, e in matrix.items() if e["covered"])
        uncovered = sorted(p for p, e in matrix.items() if not e["covered"])

        last_ok = last_error = None
        try:
            last_ok = cache.get(_key("health", "ok"))
            last_error = cache.get(_key("health", "error"))
        except Exception:  # noqa: BLE001 - see _note
            logger.debug("social health could not be read", exc_info=True)

        error_at, error_detail = last_error if last_error else (None, "")

        if not configured:
            missing = sorted({name for s in self.sources for name in s.missing})
            return AdapterHealth(
                name=self.name,
                status="not_configured",
                detail=(
                    "No social source has credentials. Set "
                    + ", ".join(missing)
                    + ". The App Store needs none and is the one source that "
                    "works with no key at all."
                ),
                detail_ar="لم تُضبط أي مصادر لمنصات التواصل",
                last_error_at=error_at,
                last_error=error_detail,
            )

        status = "available" if not uncovered else "degraded"
        detail = f"Covered: {', '.join(covered) or 'none'}."
        if uncovered:
            detail += f" Not covered: {', '.join(uncovered)}."
        return AdapterHealth(
            name=self.name,
            status=status,
            detail=detail,
            detail_ar=f"مُغطّى: {len(covered)} منصة",
            last_success_at=last_ok,
            last_error_at=error_at,
            last_error=error_detail,
        )


def _richness(record: ProfileRecord) -> int:
    """How much one record actually tells us. Used to pick between duplicates."""
    return sum(
        (
            bool(record.account_id),
            record.followers is not None,
            record.created_at is not None,
            record.verified is not None,
            bool(record.bio),
            bool(record.avatar_url),
            bool(record.display_name),
        )
    )
