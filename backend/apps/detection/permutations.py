"""Permutation generation (FR-DOM-01 … 03).

Every class the specification lists is implemented here. The part that needs
explaining is not the generation but the **cap**.

FR-DOM-03 caps permutations per brand term (default 3,000) and requires a
documented generation priority "so the cap removes the least likely candidates
first". T-04 records the position: weight by observed real-world abuse
frequency per permutation class. That is what :data:`CLASS_PRIORITY` encodes —
and the ordering is not arbitrary taste. Combosquatting and homoglyph
substitution are what credential-harvesting campaigns overwhelmingly use,
because both produce a domain a human reads as correct. Bitsquatting is real
but rare, and relies on hardware memory errors rather than on a reader's eye,
so it is the first thing dropped when the cap bites.

Generation is also **deterministic and ordered**: the same brand term always
produces the same list in the same order, so the cap removes the same
candidates every run. A cap applied to a set in arbitrary order would silently
monitor a different 3,000 domains each day.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

#: Priority order. Lower index survives the cap.
CLASS_PRIORITY: list[str] = [
    "combosquat",       # brand + login/verify/pay — the dominant phishing shape
    "homoglyph",        # visually identical to a reader
    "tld_swap",         # the exact brand on another TLD
    "replacement",      # keyboard-adjacent typo
    "omission",         # dropped character
    "transposition",    # swapped adjacent characters
    "insertion",        # keyboard-adjacent inserted character
    "hyphenation",      # hyphen added or removed
    "repetition",       # doubled character
    "vowel_swap",
    "pluralisation",
    "subdomain_abuse",  # brand as a subdomain of an attacker-owned apex
    "bitsquat",         # rare, and not aimed at the eye
]

#: Keyboard adjacency for QWERTY. Used for both replacement and insertion,
#: which are the two typo classes that depend on physical layout.
_ADJACENT: dict[str, str] = {
    "a": "qwsz", "b": "vghn", "c": "xdfv", "d": "serfcx", "e": "wsdr",
    "f": "drtgvc", "g": "ftyhbv", "h": "gyujnb", "i": "ujko", "j": "huikmn",
    "k": "jiolm", "l": "kop", "m": "njk", "n": "bhjm", "o": "iklp",
    "p": "ol", "q": "wa", "r": "edft", "s": "awedxz", "t": "rfgy",
    "u": "yhji", "v": "cfgb", "w": "qase", "x": "zsdc", "y": "tghu",
    "z": "asx",
    "0": "9o", "1": "2q", "2": "13w", "3": "24e", "4": "35r", "5": "46t",
    "6": "57y", "7": "68u", "8": "79i", "9": "80o",
}

#: Latin ↔ Cyrillic/Greek confusables (FR-DOM-01, FR-DOM-02). These are the
#: substitutions that render as the same glyph in most fonts, which is what
#: makes the resulting domain unreadable as a fake.
_HOMOGLYPHS: dict[str, tuple[str, ...]] = {
    "a": ("а", "ɑ", "α"),       # Cyrillic a, Latin alpha, Greek alpha
    "c": ("с", "ϲ"),            # Cyrillic es
    "e": ("е", "е", "ё"),       # Cyrillic ie
    "i": ("і", "ı", "ɩ", "1", "l"),
    "j": ("ј",),
    "o": ("о", "ο", "0", "ø"),  # Cyrillic o, Greek omicron, zero
    "p": ("р", "ρ"),            # Cyrillic er, Greek rho
    "s": ("ѕ",),
    "x": ("х", "χ"),
    "y": ("у", "γ"),
    "d": ("ԁ",),
    "h": ("һ",),
    "k": ("κ",),
    "l": ("ӏ", "1", "I"),
    "m": ("м",),
    "n": ("п",),
    "b": ("ƅ", "6"),
    "g": ("ɡ", "9"),
    "q": ("ԛ",),
    "t": ("τ",),
    "u": ("υ", "ս"),
    "v": ("ν",),
    "w": ("ԝ", "vv"),
    "z": ("ᴢ",),
}

#: FR-DOM-01 names these explicitly, with Arabic equivalents. The Arabic
#: terms matter: a Saudi-market phishing domain is as likely to carry
#: `tasjeel` or `dafa` transliterated as the English word.
COMBO_KEYWORDS: list[str] = [
    "login", "secure", "verify", "support", "account", "app", "pay", "careers",
    "signin", "auth", "online", "portal", "service", "update", "confirm",
    "mobile", "my", "web", "help", "wallet", "bank", "transfer",
    # Arabic equivalents, transliterated for the ASCII label space.
    "tasjeel",   # تسجيل — registration
    "dukhool",   # دخول — entry / login
    "amin",      # آمن — secure
    "tahaqaq",   # تحقق — verify
    "hisab",     # حساب — account
    "dafa",      # دفع — payment
    "wazaif",    # وظائف — jobs
    "daem",      # دعم — support
]

#: TLD swap list. `.sa` and `.com.sa` are required by FR-DOM-01; the rest are
#: the registries that actually appear in abuse data, cheap registration first.
SWAP_TLDS: list[str] = [
    "com", "net", "org", "sa", "com.sa", "co", "info", "online", "site",
    "shop", "store", "xyz", "top", "icu", "live", "app", "me", "biz",
    "cc", "io", "sbs", "cfd", "click",
]

#: Subdomain-abuse hosts: the brand appears as a subdomain of something the
#: attacker controls, so it reads correctly up to the first dot.
SUBDOMAIN_APEXES: list[str] = [
    "secure-login.com", "account-verify.net", "web-portal.info",
    "online-service.site", "app-auth.xyz",
]

_VOWELS = "aeiou"


@dataclass(frozen=True, slots=True)
class Permutation:
    value: str
    kind: str

    def __str__(self) -> str:
        return self.value


def split_domain(domain: str) -> tuple[str, str]:
    """Split into label and suffix, honouring two-part suffixes.

    ``example.com.sa`` has to split as ``("example", "com.sa")``, not
    ``("example.com", "sa")`` — otherwise every permutation of a Saudi
    commercial domain mutates the wrong half.
    """
    parts = domain.lower().strip(".").split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in {
        "com.sa", "net.sa", "org.sa", "gov.sa", "edu.sa", "med.sa", "sch.sa",
        "co.uk", "com.au", "co.za", "com.tr", "com.eg", "com.ae",
    }:
        return ".".join(parts[:-2]), ".".join(parts[-2:])
    if len(parts) >= 2:
        return ".".join(parts[:-1]), parts[-1]
    return domain, ""


# ── Generators, one per class ─────────────────────────────────────────────


def _omission(label: str) -> Iterator[str]:
    for i in range(len(label)):
        candidate = label[:i] + label[i + 1 :]
        if len(candidate) >= 2:
            yield candidate


def _insertion(label: str) -> Iterator[str]:
    for i, char in enumerate(label):
        for neighbour in _ADJACENT.get(char, ""):
            yield label[:i] + neighbour + label[i:]
            yield label[: i + 1] + neighbour + label[i + 1 :]


def _repetition(label: str) -> Iterator[str]:
    for i, char in enumerate(label):
        if char.isalnum():
            yield label[:i] + char + label[i:]


def _transposition(label: str) -> Iterator[str]:
    for i in range(len(label) - 1):
        if label[i] != label[i + 1]:
            yield label[:i] + label[i + 1] + label[i] + label[i + 2 :]


def _replacement(label: str) -> Iterator[str]:
    for i, char in enumerate(label):
        for neighbour in _ADJACENT.get(char, ""):
            yield label[:i] + neighbour + label[i + 1 :]


def _homoglyph(label: str) -> Iterator[str]:
    """Single substitutions first, then pairs.

    Single substitutions are both likelier and more deceptive — one Cyrillic
    character in an otherwise Latin domain is the classic shape — so they are
    emitted first and survive the cap.
    """
    for i, char in enumerate(label):
        for glyph in _HOMOGLYPHS.get(char, ()):
            yield label[:i] + glyph + label[i + 1 :]

    for i, first in enumerate(label):
        for first_glyph in _HOMOGLYPHS.get(first, ()):
            for j in range(i + 1, len(label)):
                for second_glyph in _HOMOGLYPHS.get(label[j], ()):
                    yield (
                        label[:i]
                        + first_glyph
                        + label[i + 1 : j]
                        + second_glyph
                        + label[j + 1 :]
                    )


def _bitsquat(label: str) -> Iterator[str]:
    """Single-bit flips that land on a valid hostname character."""
    for i, char in enumerate(label):
        for bit in range(8):
            flipped = chr(ord(char) ^ (1 << bit))
            if (flipped.isalnum() or flipped == "-") and flipped != char:
                yield label[:i] + flipped + label[i + 1 :]


def _hyphenation(label: str) -> Iterator[str]:
    if "-" in label:
        yield label.replace("-", "")
    for i in range(1, len(label)):
        if label[i - 1] != "-" and label[i] != "-":
            yield label[:i] + "-" + label[i:]


def _pluralisation(label: str) -> Iterator[str]:
    if not label.endswith("s"):
        yield label + "s"
    else:
        yield label[:-1]
    if label.endswith("y"):
        yield label[:-1] + "ies"


def _vowel_swap(label: str) -> Iterator[str]:
    for i, char in enumerate(label):
        if char in _VOWELS:
            for vowel in _VOWELS:
                if vowel != char:
                    yield label[:i] + vowel + label[i + 1 :]


def _combosquat(label: str, keywords: list[str]) -> Iterator[str]:
    """brand+word, brand-word, word-brand, wordbrand.

    Hyphenated forms are emitted before concatenated ones because they are
    both more readable and more common in observed campaigns.
    """
    for keyword in keywords:
        yield f"{label}-{keyword}"
        yield f"{keyword}-{label}"
        yield f"{label}{keyword}"
        yield f"{keyword}{label}"


# ── Composition ───────────────────────────────────────────────────────────


def generate(
    domain: str,
    *,
    cap: int = 3000,
    tlds: list[str] | None = None,
    keywords: list[str] | None = None,
    include_subdomain_abuse: bool = True,
) -> list[Permutation]:
    """Permutations of one domain, ordered by priority and capped.

    The original domain is never returned: it is the asset, not a permutation
    of it, and including it would make every scan raise a finding against the
    client's own site.
    """
    label, suffix = split_domain(domain)
    if not label:
        return []

    swap_tlds = tlds or SWAP_TLDS
    combo_keywords = keywords or COMBO_KEYWORDS

    # Keyed by value so the same string arriving from two classes is kept once,
    # attributed to the higher-priority class (because that class ran first).
    seen: dict[str, str] = {}

    def collect(kind: str, values: Iterator[str], *, with_suffix: str | None = None) -> None:
        use_suffix = suffix if with_suffix is None else with_suffix
        for value in values:
            full = f"{value}.{use_suffix}" if use_suffix else value
            if full == domain or full in seen:
                continue
            seen[full] = kind

    # Emitted in CLASS_PRIORITY order, which is what makes the cap meaningful.
    collect("combosquat", _combosquat(label, combo_keywords))
    collect("homoglyph", _homoglyph(label))

    for tld in swap_tlds:
        if tld != suffix:
            collect("tld_swap", iter([label]), with_suffix=tld)

    collect("replacement", _replacement(label))
    collect("omission", _omission(label))
    collect("transposition", _transposition(label))
    collect("insertion", _insertion(label))
    collect("hyphenation", _hyphenation(label))
    collect("repetition", _repetition(label))
    collect("vowel_swap", _vowel_swap(label))
    collect("pluralisation", _pluralisation(label))

    if include_subdomain_abuse:
        for apex in SUBDOMAIN_APEXES:
            collect("subdomain_abuse", iter([f"{label}.{apex}"]), with_suffix="")

    collect("bitsquat", _bitsquat(label))

    ranked = sorted(
        (Permutation(value=value, kind=kind) for value, kind in seen.items()),
        key=lambda p: (CLASS_PRIORITY.index(p.kind), p.value),
    )
    return ranked[:cap]


def generate_for_term(
    term: str, *, cap: int = 3000, tlds: list[str] | None = None
) -> list[Permutation]:
    """Permutations for a bare brand term with no TLD of its own.

    A brand term is a word, not a domain, so every candidate is that word (or
    a mutation of it) across the TLD list — which is a far larger space than
    for a domain, and the cap does more work.
    """
    cleaned = "".join(c for c in term.lower() if c.isalnum() or c == "-")
    if not cleaned:
        return []
    return generate(
        f"{cleaned}.com", cap=cap, tlds=tlds or SWAP_TLDS, include_subdomain_abuse=True
    )


def class_counts(permutations: list[Permutation]) -> dict[str, int]:
    """Coverage per class, so FR-DOM-01 can be measured rather than asserted."""
    counts: dict[str, int] = {}
    for permutation in permutations:
        counts[permutation.kind] = counts.get(permutation.kind, 0) + 1
    return counts


def is_confusable(value: str) -> bool:
    """Whether a label mixes scripts in a way designed to deceive (FR-DOM-02).

    Mixed script alone is the signal. A wholly Arabic or wholly Cyrillic
    domain is perfectly legitimate; one that mixes Latin with another script
    inside a single label is not something a genuine registrant does.
    """
    label, _ = split_domain(value)
    for part in label.split("."):
        scripts = {_script_of(char) for char in part if char.isalpha()}
        scripts.discard("common")
        if len(scripts) > 1:
            return True
    return False


def _script_of(char: str) -> str:
    code = ord(char)
    if code < 0x80:
        return "latin"
    if 0x0400 <= code <= 0x04FF:
        return "cyrillic"
    if 0x0370 <= code <= 0x03FF:
        return "greek"
    if 0x0600 <= code <= 0x06FF or 0x0750 <= code <= 0x077F:
        return "arabic"
    if 0x0100 <= code <= 0x024F:
        return "latin"
    return "common"
