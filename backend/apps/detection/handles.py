"""Handle generation for social, app-store and marketplace channels (FR-SOC-03).

The sibling of :mod:`apps.detection.permutations`, and deliberately not an
extension of it, because a handle is not a domain and the differences are the
whole problem:

**There is no TLD.** Half of what makes domain permutation productive is the
suffix space — the exact brand on twenty-three other registries. A handle has
one namespace per platform, so the generative pressure moves entirely into
affixes, which is why ``suffix_official`` leads :data:`CLASS_PRIORITY` where
``combosquat`` leads the domain one.

**The syntax is per-platform and contradictory.** X allows fifteen characters
and underscores; Instagram allows thirty and also periods; Telegram demands at
least five, forbids periods and must start with a letter. A candidate that is
valid nowhere is a lookup wasted against a rate-limited API, so generation is
platform-neutral and :func:`for_platform` filters and folds it afterwards.

**The dominant shape is a claim of authority, not a typo.** Nobody mistypes
their way to an impersonating account — they are found by search, so the name
has to read as *more* official than the real one rather than confusably similar
to it. ``stcpay_official``, ``stcpay.support``, ``stcpayksa`` are what the abuse
actually looks like, and keyboard-adjacency typos are near the bottom.

Everything else matches the domain generator by design: deterministic, emitted
in priority order, capped so the cap removes the least likely candidates first.
A cap applied to a set in arbitrary order would probe a different three hundred
handles every day and call it monitoring.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from apps.common.enums import Platform

#: Priority order. Lower index survives the cap.
CLASS_PRIORITY: list[str] = [
    "suffix_official",   # stcpay_official — a claim of authority, the dominant shape
    "suffix_support",    # stcpay.support — the shape that opens a conversation
    "locale",            # stcpayksa — plausible to a local audience
    "separator",         # stc_pay, stc.pay — the same name, differently punctuated
    "prefix",            # officialstcpay
    "digit_suffix",      # stcpay2024, stcpay01
    "replacement",       # keyboard-adjacent typo
    "omission",
    "transposition",
    "repetition",
    "leet",              # stcp4y — rare, and aimed at a filter rather than an eye
]

#: Claims of officialdom. First because FR-SOC-07 names "claims of official
#: status" as a severity factor, and the handle is where the claim starts.
OFFICIAL_TOKENS: list[str] = [
    "official", "officialpage", "theofficial", "real", "verified",
    "original", "hq", "global",
]

#: The shapes that exist to start a conversation with a victim. A fake support
#: account is the one that asks for a one-time password.
SUPPORT_TOKENS: list[str] = [
    "support", "help", "helpdesk", "care", "customercare", "customerservice",
    "service", "team", "info", "contact", "assist", "agent",
    # Arabic equivalents, transliterated for the Latin handle space. The same
    # list as the domain generator's, for the same reason: an Arabic-speaking
    # audience reads these as the brand's own.
    "daem",      # دعم — support
    "khidma",    # خدمة — service
    "musaada",   # مساعدة — help
]

#: Tokens that make a handle plausible to a local audience. Saudi first,
#: because that is the market, then the Gulf, then the region.
LOCALE_TOKENS: list[str] = [
    "ksa", "sa", "saudi", "saudia", "arabia", "riyadh", "jeddah",
    "gulf", "khaleej", "gcc", "mena", "me", "arab",
]

#: Years and short numbers an impersonator appends when the handle it wanted is
#: taken. Not a wide range: 2026 and 01 are the ones that occur.
DIGIT_TOKENS: list[str] = ["1", "01", "2", "02", "24", "2025", "2026", "0"]

#: Separators a handle may legally carry. Generated for all of them and filtered
#: per platform afterwards.
SEPARATORS: tuple[str, ...] = ("_", ".", "-", "")

_LEET: dict[str, str] = {"a": "4", "e": "3", "i": "1", "o": "0", "s": "5", "t": "7"}

#: Keyboard adjacency, duplicated from permutations rather than imported, so a
#: change to the domain generator's typo model cannot silently change the handle
#: one. They answer different questions and are tuned separately.
_ADJACENT: dict[str, str] = {
    "a": "qwsz", "b": "vghn", "c": "xdfv", "d": "serfcx", "e": "wsdr",
    "f": "drtgvc", "g": "ftyhbv", "h": "gyujnb", "i": "ujko", "j": "huikmn",
    "k": "jiolm", "l": "kop", "m": "njk", "n": "bhjm", "o": "iklp",
    "p": "ol", "q": "wa", "r": "edft", "s": "awedxz", "t": "rfgy",
    "u": "yhji", "v": "cfgb", "w": "qase", "x": "zsdc", "y": "tghu",
    "z": "asx",
}


@dataclass(frozen=True, slots=True)
class HandleCandidate:
    value: str
    kind: str

    def __str__(self) -> str:
        return self.value


# ── Per-platform syntax ───────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class HandleRules:
    """What one platform will accept as a handle, and where it lives.

    ``url`` is not decoration: it is how a candidate is confirmed and how the
    page is captured as evidence, so a platform with no public profile URL has
    no probe and must be reached another way.
    """

    allowed: str          # character class body, e.g. "a-z0-9._"
    minimum: int
    maximum: int
    url: str              # format string taking `handle`
    must_start_alpha: bool = False

    def fold(self, handle: str) -> str:
        """Strip characters this platform forbids rather than rejecting outright.

        ``stcpay.official`` on X becomes ``stcpayofficial``, which is a real
        handle somebody could hold. Dropping the candidate instead would lose
        the most likely shape on the platform with the tightest syntax.
        """
        return re.sub(rf"[^{self.allowed}]", "", handle)

    def accepts(self, handle: str) -> bool:
        if not self.minimum <= len(handle) <= self.maximum:
            return False
        if self.must_start_alpha and not handle[:1].isalpha():
            return False
        return re.fullmatch(rf"[{self.allowed}]+", handle) is not None


#: Public profile URL and handle syntax per platform.
#:
#: Absent entries are deliberate. WhatsApp addresses a phone number rather than
#: a handle; Apple's App Store and Google Play address a numeric id and a
#: package name, neither of which is generated from a brand term — those two are
#: found by searching their own catalogues (the App Store's search API, and for
#: Play an official web search scoped to the store), not by probing names.
RULES: dict[str, HandleRules] = {
    Platform.INSTAGRAM: HandleRules("a-z0-9._", 1, 30, "https://www.instagram.com/{handle}/"),
    Platform.FACEBOOK: HandleRules("a-z0-9.", 5, 50, "https://www.facebook.com/{handle}"),
    Platform.X: HandleRules("a-z0-9_", 1, 15, "https://x.com/{handle}"),
    Platform.TIKTOK: HandleRules("a-z0-9._", 2, 24, "https://www.tiktok.com/@{handle}"),
    Platform.YOUTUBE: HandleRules("a-z0-9._-", 3, 30, "https://www.youtube.com/@{handle}"),
    Platform.TELEGRAM: HandleRules(
        "a-z0-9_", 5, 32, "https://t.me/{handle}", must_start_alpha=True
    ),
    Platform.LINKEDIN: HandleRules(
        "a-z0-9-", 3, 100, "https://www.linkedin.com/company/{handle}"
    ),
    Platform.SNAPCHAT: HandleRules(
        "a-z0-9._-", 3, 15, "https://www.snapchat.com/add/{handle}", must_start_alpha=True
    ),
}

#: Platforms a generated handle can be confirmed against at all.
PROBEABLE: frozenset[str] = frozenset(RULES)


def profile_url(platform: str, handle: str) -> str:
    """The canonical public address of one account, or empty if there is none."""
    rules = RULES.get(platform)
    return rules.url.format(handle=handle) if rules else ""


def normalise(value: str) -> str:
    """Fold a handle to the form matching and uniqueness are done on.

    Mirrors ``apps.assets.services.normalise`` for a social handle — leading
    ``@`` removed, lowercased — and additionally accepts a pasted profile URL,
    because pasting the address bar is the expected case and
    ``https://www.instagram.com/stcpay.ksa/`` is what a person actually has in
    their clipboard when they report an impersonator.
    """
    raw = (value or "").strip()
    if not raw:
        return ""

    if "://" in raw or raw.lower().startswith(("www.", "t.me/", "instagram.com")):
        raw = re.sub(r"^[a-z][a-z0-9+.-]*://", "", raw, flags=re.IGNORECASE)
        raw = raw.split("?")[0].split("#")[0].rstrip("/")
        # The last non-empty path segment is the handle on every platform in
        # RULES except LinkedIn, where it follows /company/ or /in/ — and is
        # still the last segment.
        raw = raw.split("/")[-1]

    return raw.lstrip("@").strip().lower()


def for_platform(
    candidates: Iterable[HandleCandidate], platform: str
) -> list[HandleCandidate]:
    """Fold and filter generated handles to what one platform will accept.

    Order is preserved, so the cap that was applied at generation still means
    what it meant. Folding can collapse two candidates onto one — ``stc_pay``
    and ``stc.pay`` both become ``stcpay`` on X — and the first wins, which is
    the higher-priority class because generation emitted it first.
    """
    rules = RULES.get(platform)
    if rules is None:
        return []

    seen: dict[str, str] = {}
    for candidate in candidates:
        folded = rules.fold(candidate.value)
        if folded and folded not in seen and rules.accepts(folded):
            seen[folded] = candidate.kind
    return [HandleCandidate(value=value, kind=kind) for value, kind in seen.items()]


# ── Generation ────────────────────────────────────────────────────────────


def _affixed(stem: str, tokens: list[str], *, prefix: bool = False) -> Iterator[str]:
    """``stem`` joined to each token by each separator, in both orders."""
    for token in tokens:
        for separator in SEPARATORS:
            yield f"{token}{separator}{stem}" if prefix else f"{stem}{separator}{token}"


def _separator_variants(words: list[str]) -> Iterator[str]:
    """The same words, differently punctuated. ``stc pay`` → ``stc_pay``, ``stc.pay``."""
    if len(words) < 2:
        return
    for separator in SEPARATORS:
        yield separator.join(words)


def _replacement(stem: str) -> Iterator[str]:
    for i, char in enumerate(stem):
        for neighbour in _ADJACENT.get(char, ""):
            yield stem[:i] + neighbour + stem[i + 1 :]


def _omission(stem: str) -> Iterator[str]:
    for i in range(len(stem)):
        yield stem[:i] + stem[i + 1 :]


def _transposition(stem: str) -> Iterator[str]:
    for i in range(len(stem) - 1):
        if stem[i] != stem[i + 1]:
            yield stem[:i] + stem[i + 1] + stem[i] + stem[i + 2 :]


def _repetition(stem: str) -> Iterator[str]:
    for i, char in enumerate(stem):
        if char.isalnum():
            yield stem[:i] + char + stem[i:]


def _leet(stem: str) -> Iterator[str]:
    for i, char in enumerate(stem):
        if char in _LEET:
            yield stem[:i] + _LEET[char] + stem[i + 1 :]


def generate(
    term: str,
    *,
    cap: int = 500,
    platform: str | None = None,
    official_tokens: list[str] | None = None,
    support_tokens: list[str] | None = None,
    locale_tokens: list[str] | None = None,
) -> list[HandleCandidate]:
    """Candidate handles for one brand term, ordered by priority and capped.

    The term itself is returned — unlike the domain generator, which excludes
    the asset it was given. A brand term is not an account: ``stcpay`` on
    Instagram is a handle somebody holds, and whether that somebody is the brand
    is exactly the question. The caller allowlists the tenant's own handles
    (FR-SOC-05) rather than the generator assuming them.

    Pass ``platform`` to fold and filter to one platform's syntax in the same
    call; omit it for the platform-neutral set.

    **The cap counts what will actually be probed.** With a platform, folding
    happens first and the cap is applied to the result — because the caller
    passes a cap as a budget of API calls against a free tier, and a cap of
    twenty that yields sixteen probes is a budget that silently under-spends.
    Folding can only ever collapse candidates (two spellings becoming one
    handle), never add them, so capping first would make the shortfall grow with
    how restrictive the platform's syntax is: worst on X, which is the platform
    where the budget matters most.
    """
    words = [w for w in re.split(r"[^a-z0-9]+", (term or "").lower()) if w]
    if not words:
        return []
    stem = "".join(words)

    # Insertion-ordered, and the insertion order is the point: see the sort
    # below. The value is (class, position within the class).
    seen: dict[str, tuple[str, int]] = {}

    def collect(kind: str, values: Iterable[str]) -> None:
        for value in values:
            cleaned = value.strip("._-")
            if cleaned and cleaned not in seen:
                seen[cleaned] = (kind, len(seen))

    # The term as written, attributed to the class that would have produced it,
    # so it is never dropped by the cap.
    collect("suffix_official", [stem])

    collect("suffix_official", _affixed(stem, official_tokens or OFFICIAL_TOKENS))
    collect("suffix_support", _affixed(stem, support_tokens or SUPPORT_TOKENS))
    collect("locale", _affixed(stem, locale_tokens or LOCALE_TOKENS))
    collect("separator", _separator_variants(words))
    collect("prefix", _affixed(stem, official_tokens or OFFICIAL_TOKENS, prefix=True))
    collect("digit_suffix", _affixed(stem, DIGIT_TOKENS))
    collect("replacement", _replacement(stem))
    collect("omission", _omission(stem))
    collect("transposition", _transposition(stem))
    collect("repetition", _repetition(stem))
    collect("leet", _leet(stem))

    # Ordered by class, then by the order the class emitted it — NOT
    # alphabetically, which is where the domain generator and this one part
    # company. A domain generator's classes are homogeneous: one combosquat is
    # as likely as another, so sorting by value is a free way to be
    # deterministic. These classes are not. `official` is worth more than `hq`
    # is worth more than `global`, and that order is the token lists above — so
    # sorting by value would make a cap of thirty probe `stcpay-global` and
    # `stcpay-hq` while dropping `stcpay_official`, which is the single likeliest
    # handle an impersonator holds. Insertion order is still deterministic,
    # because the token lists are.
    ranked = sorted(
        (
            HandleCandidate(value=value, kind=kind)
            for value, (kind, _position) in seen.items()
        ),
        key=lambda c: (CLASS_PRIORITY.index(c.kind), seen[c.value][1]),
    )

    if platform:
        return for_platform(ranked, platform)[:cap]
    return ranked[:cap]


def class_counts(candidates: list[HandleCandidate]) -> dict[str, int]:
    """Coverage per class, so FR-SOC-03 can be measured rather than asserted."""
    counts: dict[str, int] = {}
    for candidate in candidates:
        counts[candidate.kind] = counts.get(candidate.kind, 0) + 1
    return counts


# ── Similarity ────────────────────────────────────────────────────────────


def similarity(left: str, right: str) -> float:
    """How alike two names are, from 0.0 to 1.0, ignoring punctuation and case.

    Normalised Levenshtein distance over the alphanumeric characters only,
    because ``STC Pay`` and ``stc_pay`` and ``stcpay`` are the same name wearing
    different punctuation, and a comparison that treats them as different would
    miss the commonest impersonation of all: the exact name, taken on a platform
    the brand does not use.

    Used for the display name as well as the handle. A handle can be
    unremarkable while the display name is a verbatim copy of the brand, which
    is the pair that most reliably indicates impersonation rather than
    coincidence.
    """
    a = "".join(c for c in (left or "").lower() if c.isalnum())
    b = "".join(c for c in (right or "").lower() if c.isalnum())
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0

    # Two rows rather than a full matrix: these are names, but the function is
    # called once per candidate per scan and the allocation adds up.
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        current = [i]
        for j, cb in enumerate(b, start=1):
            current.append(
                min(
                    previous[j] + 1,
                    current[j - 1] + 1,
                    previous[j - 1] + (ca != cb),
                )
            )
        previous = current

    return 1.0 - previous[-1] / max(len(a), len(b))


def contains_brand(text: str, term: str) -> bool:
    """Whether ``term`` appears in ``text`` once punctuation and case are gone.

    The cheap half of name matching, and the one that catches a display name
    like "STC Pay | Customer Care" that a distance measure scores poorly
    precisely because the impersonator added words.
    """
    haystack = "".join(c for c in (text or "").lower() if c.isalnum())
    needle = "".join(c for c in (term or "").lower() if c.isalnum())
    return bool(needle) and needle in haystack
