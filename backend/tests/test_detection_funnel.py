"""Two numbers the detection funnel used to get wrong.

Both were silent. Neither raised, neither failed a test, and both made a
working scan describe itself incorrectly — which on this product is worse than
a crash, because the funnel's own counts are the thing an operator reads to
decide whether detection is working at all.

  * ``brand_term_in_label`` excluded an exact match, so the brand name verbatim
    on another TLD — the most obvious impersonation shape there is — scored
    nothing from the one identifier rule that should plainly fire, and a parked
    look-alike then landed below the raise threshold and was never seen.

  * ``assets_checked`` was assigned after the asset loop and inside the ``try``
    that catches a degraded feed, so every partial run reported nought assets
    checked next to a candidate count in the hundreds.
"""

from __future__ import annotations

import pytest

from adapters.base import reset_adapter_cache
from apps.common.context import system_context, tenant_context
from apps.detection.models import ScanRun
from apps.detection.services import _carries_brand_term

# ── brand_term_in_label (FR-SCORE) ────────────────────────────────────────


@pytest.mark.parametrize(
    ("brand", "candidate", "expected"),
    [
        # The regression. `generate` emits the brand on every other TLD as
        # `tld_swap`, and each one arrives here with a label identical to the
        # brand's.
        ("stcpay", "stcpay", True),
        # Separators are not part of the term: splitting a brand with a hyphen
        # is an evasion, not a different name.
        ("stcpay", "stc-pay", True),
        ("stcpay", "s-t-c-p-a-y", True),
        # The cases that always worked, kept so a future change to the
        # separator handling cannot quietly lose them.
        ("stcpay", "stcpaysupport", True),
        ("stcpay", "login-stcpay", True),
        ("stcpay", "secure.stcpay", True),
        # Mutations that are *not* the brand term. These score through the
        # typo and homoglyph rules instead, and must not also collect this
        # one — a dropped character is not the brand term appearing in a
        # longer name.
        ("stcpay", "stcpy", False),
        ("stcpay", "stcpaa", False),
        ("stcpay", "paystc", False),
        ("stcpay", "unrelated", False),
        # A brand term that reduces to nothing cannot be contained in
        # anything. Without the guard this matched every candidate, since the
        # empty string is a substring of every string.
        ("", "stcpay", False),
        ("--", "stcpay", False),
    ],
)
def test_carries_brand_term(brand: str, candidate: str, expected: bool):
    assert _carries_brand_term(brand, candidate) is expected


def test_exact_brand_on_another_tld_scores_the_identifier_rule(scoring_rules):
    """The end of the chain the bug broke: +10, which clears the threshold.

    Asserted through the real rule catalogue rather than on the boolean, so
    the test fails if the rule is renamed or unweighted as well as if the
    predicate regresses.
    """
    from apps.scoring.engine import Observation, evaluate

    observation = Observation(
        abuse_type="combosquat",
        registered=True,
        resolves=True,
        brand_term_in_label=_carries_brand_term("stcpay", "stcpay"),
    )
    result = evaluate(observation)

    fired = {factor.code for factor in result.factors if factor.contribution}
    assert "brand_term_in_label" in fired
    assert result.score >= 10


# ── assets_checked on a degraded run (FR-SCH-06) ──────────────────────────


def test_degraded_scan_reports_the_asset_it_was_working_on(
    db, tenant_a, asset_a, scoring_rules, settings
):
    """A feed that dies on the first lookup still accounts for the asset.

    ``UnavailableFeedProvider`` fails every call, so the first candidate of the
    first asset raises and the run degrades at the earliest possible point —
    which is exactly the case that used to report zero.
    """
    from apps.detection.services import run_scan

    settings.FEED_PROVIDER = "adapters.feeds.mock.UnavailableFeedProvider"
    reset_adapter_cache()
    try:
        with system_context("test"), tenant_context(str(tenant_a.pk)):
            summary = run_scan(tenant_a, trigger=ScanRun.Trigger.MANUAL, permutation_cap=5)
    finally:
        reset_adapter_cache()

    run = summary.run
    run.refresh_from_db()

    assert run.status == ScanRun.Status.PARTIAL
    assert summary.errors, "a degraded run has to say what went wrong"
    # The regression: this was 0, which reads as "the pass did nothing".
    assert run.assets_checked == 1
