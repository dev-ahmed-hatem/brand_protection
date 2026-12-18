"""Handle generation for the social channels.

No network, no database, no settings — this module is pure functions over a
string, which is what makes it the cheapest place to pin down the behaviour the
whole social pass depends on.

The properties worth protecting here are not "it produces plausible handles".
They are: the order is deterministic and priority-first, so the cap removes the
least likely candidates rather than an arbitrary slice; the cap counts what will
actually be probed, because it is an API-call budget against a daily quota; and
a platform's syntax is applied by folding rather than by discarding, because the
platform with the tightest syntax (X, at fifteen characters) is the one where
losing candidates costs most.
"""

from __future__ import annotations

import pytest

from apps.common.enums import Platform
from apps.detection import handles as H

TERM = "STC Pay"


# ── Ordering and the cap ──────────────────────────────────────────────────


def test_generation_is_deterministic():
    """The same term yields the same list, in the same order, every time."""
    first = [c.value for c in H.generate(TERM, cap=120)]
    second = [c.value for c in H.generate(TERM, cap=120)]
    assert first == second


def test_spelling_of_the_term_does_not_change_the_result():
    """``STC Pay``, ``stc  pay`` and ``stc-pay`` are the same brand."""
    base = [c.value for c in H.generate("STC Pay", cap=60)]
    assert [c.value for c in H.generate("stc  pay", cap=60)] == base
    assert [c.value for c in H.generate("STC-PAY", cap=60)] == base


def test_the_term_itself_is_always_offered():
    """Unlike the domain generator, which excludes the asset it was given.

    ``stcpay`` on Instagram is a handle somebody holds, and whether that
    somebody is the brand is the question the scan exists to answer. The caller
    allowlists the tenant's own handles (FR-SOC-05); the generator does not
    assume them.
    """
    assert H.generate(TERM, cap=1)[0].value == "stcpay"


def test_the_cap_drops_the_least_likely_classes_first():
    """FR-SOC-03's priority, made observable.

    A tight cap must keep the claims of officialdom and drop the leetspeak, not
    the other way round.
    """
    tight = H.class_counts(H.generate(TERM, cap=20))
    wide = H.class_counts(H.generate(TERM, cap=10_000))

    assert "suffix_official" in tight
    assert "leet" in wide and "leet" not in tight
    for kind in tight:
        assert H.CLASS_PRIORITY.index(kind) < H.CLASS_PRIORITY.index("leet")


def test_official_beats_alphabetical_within_a_class():
    """The regression this ordering exists to prevent.

    Sorting by value inside a class — which is what the *domain* generator does,
    correctly, because one combosquat is as likely as another — would put
    ``stcpay-global`` and ``stcpay-hq`` ahead of ``stcpay_official``, because
    ``g`` and ``h`` sort before ``o``. A cap of thirty would then spend the whole
    budget on the least likely members of the most likely class.
    """
    values = [c.value for c in H.generate(TERM, cap=8)]
    assert "stcpay_official" in values
    assert "stcpay_global" not in values
    assert values.index("stcpay_official") < values.index("stcpay.officialpage")


def test_an_empty_term_yields_nothing():
    assert H.generate("") == []
    assert H.generate("   ") == []
    assert H.generate("!!!") == []


# ── Per-platform syntax ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "platform",
    [Platform.INSTAGRAM, Platform.X, Platform.TELEGRAM, Platform.TIKTOK,
     Platform.YOUTUBE, Platform.LINKEDIN, Platform.SNAPCHAT, Platform.FACEBOOK],
)
def test_every_candidate_is_valid_on_the_platform_it_was_folded_for(platform):
    rules = H.RULES[platform]
    for candidate in H.generate(TERM, cap=80, platform=platform):
        assert rules.accepts(candidate.value), (
            f"{candidate.value!r} is not a valid {platform} handle"
        )


def test_the_cap_counts_probes_not_pre_fold_candidates():
    """A cap is a budget of API calls, so it has to mean what it says.

    Folding can only collapse candidates, never add them — ``stcpay.official``
    and ``stcpay-official`` both become ``stcpayofficial`` on X — so capping
    before folding under-spends the budget, and under-spends it worst on the
    platform with the tightest syntax, which is where the budget matters most.
    """
    for platform in (Platform.INSTAGRAM, Platform.X, Platform.TELEGRAM):
        assert len(H.generate(TERM, cap=20, platform=platform)) == 20


def test_x_folds_rather_than_discarding():
    """X forbids periods and allows fifteen characters.

    ``stcpay.official`` is dropped by a filter and becomes ``stcpayofficial`` by
    a fold — and the second is a handle somebody could actually hold, which is
    the whole point of looking.
    """
    values = [c.value for c in H.generate(TERM, cap=40, platform=Platform.X)]
    assert "stcpayofficial" in values
    assert all("." not in v for v in values)
    assert all(len(v) <= 15 for v in values)


def test_telegram_requires_a_leading_letter_and_five_characters():
    rules = H.RULES[Platform.TELEGRAM]
    assert not rules.accepts("2stcpay")
    assert not rules.accepts("stc")
    assert rules.accepts("stcpay")


def test_an_unknown_platform_yields_nothing_rather_than_everything():
    """A platform with no handle syntax has no handles to probe.

    Returning the unfolded list would send Instagram-shaped handles at a
    platform that addresses a numeric id, and spend the budget on certain
    failure.
    """
    assert H.generate(TERM, cap=20, platform="app_store") == []
    assert H.for_platform(H.generate(TERM, cap=5), "google_play") == []


def test_profile_url_is_only_offered_where_one_exists():
    assert H.profile_url(Platform.TIKTOK, "stcpay") == "https://www.tiktok.com/@stcpay"
    assert H.profile_url(Platform.TELEGRAM, "stcpay") == "https://t.me/stcpay"
    # WhatsApp addresses a phone number, and the stores address an id.
    assert H.profile_url(Platform.WHATSAPP, "stcpay") == ""
    assert H.profile_url(Platform.APP_STORE, "stcpay") == ""


# ── Normalisation ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("@STCPay_Official", "stcpay_official"),
        ("  stcpay.ksa  ", "stcpay.ksa"),
        ("https://www.instagram.com/stcpay.ksa/", "stcpay.ksa"),
        ("https://www.tiktok.com/@stcpay.care", "stcpay.care"),
        ("https://t.me/stcpaysupport", "stcpaysupport"),
        ("https://x.com/stcpay?ref=share", "stcpay"),
        ("https://sa.linkedin.com/company/stc-pay", "stc-pay"),
        ("", ""),
    ],
)
def test_normalise_accepts_a_pasted_profile_url(given, expected):
    """Pasting the address bar is the expected case, not the exotic one.

    What somebody has in their clipboard when they report an impersonator is a
    URL, not a bare handle.
    """
    assert H.normalise(given) == expected


# ── Similarity ────────────────────────────────────────────────────────────


def test_punctuation_and_case_do_not_make_a_different_name():
    """The commonest impersonation is the exact name on a platform the brand
    does not use, so a comparison that treats ``STC Pay`` and ``stcpay`` as
    different would miss it entirely."""
    assert H.similarity("STC Pay", "stcpay") == 1.0
    assert H.similarity("STC Pay", "stc_pay") == 1.0
    assert H.similarity("stc.pay", "STCPAY") == 1.0


def test_similarity_falls_off_with_distance():
    assert H.similarity("stcpay", "stcpaay") > 0.8
    assert H.similarity("stcpay", "stcbank") < 0.8
    assert H.similarity("stcpay", "randomshop") < 0.3


def test_similarity_of_nothing_is_zero_not_one():
    """Two empty names are not a match. They are an absence of evidence."""
    assert H.similarity("", "") == 0.0
    assert H.similarity("stcpay", "") == 0.0


def test_contains_brand_catches_the_name_a_distance_measure_misses():
    """"STC Pay | Customer Care" scores poorly on edit distance *because* the
    impersonator added words, which is the opposite of reassuring."""
    assert H.contains_brand("STC Pay | Customer Care", "stcpay")
    assert H.contains_brand("stc-pay official", "STC Pay")
    assert not H.contains_brand("Al Rajhi Bank", "stcpay")
    assert not H.contains_brand("", "stcpay")
