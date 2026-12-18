"""The social, app-store and marketplace collection contract (FR-SOC-01 … 08).

A fifth interface alongside feeds, capture, LLM and mail, and it exists as its
own interface rather than as more methods on ``FeedProvider`` because the
question is a different shape. Enrichment asks "what is true about this one
host" and collection asks "what appeared in the world since I last looked".
This asks **"who is pretending to be this brand, and where"** — which has no
cursor, no apex, and no registry.

What makes it awkward, and what the two methods below encode, is that *the
platforms do not offer the same thing as each other*:

====================  ===================================  ================
Platform              Official route                       Can it search?
====================  ===================================  ================
YouTube               Data API v3 ``search.list``          yes, by name
Apple App Store       iTunes Search API                    yes, by name
Instagram             Graph ``business_discovery``         no — exact handle
X                     API v2 user lookup                   no — exact handle
Facebook Pages        Page search was removed               no
TikTok, LinkedIn      partner- or research-gated           no
Telegram              the public ``t.me`` page             existence only
Google Play           no search API exists                 no
====================  ===================================  ================

So there are two verbs and they are not interchangeable.
:meth:`search_profiles` is "ask who matches this name", which only some sources
can answer. :meth:`lookup_profile` is "tell me about exactly this handle",
which is what the rest are limited to — and which is only useful downstream of
a generator that proposes handles worth asking about
(``apps.detection.handles``).

**No scraping, anywhere.** FR-SOC-01 forbids it outright and there is no
permitted fallback that uses it. Where a platform offers no search, the route is
an *official web-search API* scoped with ``site:`` — a query to a search engine,
which is a thing search engines are for, rather than automated browsing of an
authenticated platform surface.

**An unconfigured source must say so.** The rule the feed adapter learned the
hard way (FEED-01): returning an empty result for a source that was never asked
is indistinguishable from asking and finding nothing, and the second is a
finding while the first is a configuration error. So a source with no credential
raises :class:`~adapters.base.AdapterUnavailable` naming the variable, and
:class:`ProfileBatch` carries ``partial`` for the case where some sources
answered and others could not.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol, runtime_checkable

from adapters.base import Adapter, AdapterHealth


@dataclass(frozen=True, slots=True)
class ProfileRecord:
    """One account, listing or seller, as a platform described it.

    Every field after ``platform`` and ``handle`` is optional, because what a
    platform will tell you differs per platform and per access level, and
    FR-SOC-08 requires that difference to be visible rather than papered over.
    A follower count of ``None`` means "this source does not report one"; zero
    means the account genuinely has none, and conflating the two would let a
    scoring rule treat an unknown as a reassurance.
    """

    platform: str
    #: Normalised: no leading ``@``, lowercased. The identity within a platform.
    handle: str
    #: The platform's own identifier, where it gives one. Survives a rename.
    account_id: str = ""
    display_name: str = ""
    profile_url: str = ""
    avatar_url: str = ""
    bio: str = ""

    followers: int | None = None
    posts: int | None = None
    verified: bool | None = None
    created_at: datetime | None = None

    #: Which route found this: ``search`` (the platform's own), ``websearch``
    #: (an official search engine, scoped), ``lookup`` (asked about by name),
    #: or ``probe`` (confirmed by retrieving the public profile page).
    discovered_via: str = "search"
    #: The source that produced it, for attribution on the finding.
    source: str = ""
    #: The response as received, minus anything not needed. Kept because the
    #: useful fields differ per platform and a column cannot be added per
    #: platform.
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def identity(self) -> str:
        """Platform plus handle. What deduplication is done on (FR-CASE-01)."""
        return f"{self.platform}:{self.handle}"


@dataclass(frozen=True, slots=True)
class ProfileBatch:
    """What one request to one or more sources returned."""

    records: tuple[ProfileRecord, ...] = ()
    #: True when at least one source could not be read — rate limited,
    #: unreachable, or answering an error. The caller must not treat the batch
    #: as a complete picture, and must not record the scan as a clean pass.
    partial: bool = False
    #: Per-source note, keyed by source name. Carries the reason a source was
    #: skipped so an operator can read it rather than infer it.
    notes: dict[str, str] = field(default_factory=dict)
    #: Sources that actually answered.
    sources: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.records)


#: What :meth:`SocialProvider.lookup_profile` returns when a platform cannot
#: answer the question — distinct from "no such account".
#:
#: Instagram and Facebook serve a login wall to an unauthenticated client, so a
#: public retrieval of a profile URL there cannot distinguish a handle that does
#: not exist from one that does. Reporting that as "not found" would mark a real
#: impersonator as clear, which is the one error this platform must not make, so
#: the absence of an answer is itself an answer.
UNKNOWN = "unknown"


@runtime_checkable
class SocialProvider(Protocol):
    """What a social, app-store or marketplace implementation must offer."""

    name: str
    synthetic: bool

    def health(self) -> AdapterHealth: ...

    def search_profiles(
        self,
        term: str,
        *,
        platforms: tuple[str, ...] = (),
        limit: int = 25,
    ) -> ProfileBatch:
        """Accounts, listings or sellers whose name resembles ``term``.

        Only some platforms can answer this; the rest contribute nothing and say
        why in ``notes`` rather than returning silence.
        """
        ...

    def lookup_profile(self, platform: str, handle: str) -> ProfileRecord | None:
        """One account by exact handle.

        ``None`` means the platform answered and there is no such account.
        A platform that *cannot* answer raises
        :class:`~adapters.base.AdapterUnavailable` instead, so the two are never
        confused — see :data:`UNKNOWN`.
        """
        ...

    def capabilities(self) -> dict[str, dict[str, Any]]:
        """Per-platform capability matrix (FR-SOC-08).

        What this deployment can actually do right now, per platform, at its
        current credentials: whether it can search, whether it can look up by
        handle, and which environment variable is missing when it cannot. The
        integrations screen reads it, because "social monitoring" is not one
        capability and presenting it as one is how a client comes to believe
        they have coverage they do not have.
        """
        ...


class BaseSocialProvider(Adapter):
    """Default refusals, so a partial implementation fails loudly."""

    name = "social"

    def search_profiles(
        self, term: str, *, platforms: tuple[str, ...] = (), limit: int = 25
    ) -> ProfileBatch:
        raise NotImplementedError(f"{self.name} does not implement profile search")

    def lookup_profile(self, platform: str, handle: str) -> ProfileRecord | None:
        raise NotImplementedError(f"{self.name} does not implement profile lookup")

    def capabilities(self) -> dict[str, dict[str, Any]]:
        raise NotImplementedError(f"{self.name} does not report a capability matrix")
