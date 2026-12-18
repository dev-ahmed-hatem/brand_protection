"""The scoring engine.

Takes a set of observations and produces a score, a severity and the list of
factors that explain both. The rules themselves live in the database
(FR-SCORE-03); this module decides which of them fired and what each
contributed.

Two properties are requirements rather than choices:

**Nothing opaque sets a severity.** An agent proposal is an input to a rule,
never a substitute for one (FR-SCORE-02). The agent's proposed severity is
deliberately not consulted here at all — it is recorded on the invocation and
shown to an analyst, and the severity this engine computes is the one the case
carries.

**Mandatory rules force a floor.** FR-SCORE-04 requires a live credential form
on a page resembling the brand to be ``high`` or above, and FR-SCORE-05
requires a verified active executive impersonation to be ``critical``. A floor
is applied after the arithmetic, so no combination of negative weights can
reason its way underneath one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from apps.common.enums import SEVERITY_ORDER, SEVERITY_RANK, Severity

from .models import ScoringRule

#: Score thresholds, most severe first. Checked in order, so the first
#: threshold met wins.
THRESHOLDS: list[tuple[int, str]] = [
    (80, Severity.CRITICAL),
    (60, Severity.HIGH),
    (35, Severity.MEDIUM),
    (15, Severity.LOW),
    (0, Severity.INFORMATIONAL),
]

SCORE_MAX = 100

#: Visual similarity: a Hamming distance between 64-bit perceptual hashes at
#: or below this is treated as the same image. Measured against the mock
#: capture provider, where clones land at 2–7 and unrelated pages at 28–40,
#: so the gap is wide and the threshold is not delicate. T-06 revisits it
#: against real captures.
PHASH_MATCH_DISTANCE = 12


@dataclass(slots=True)
class Observation:
    """What was observed about one candidate, in rule-ready form.

    A flat record rather than the Finding model, so the engine can be run
    against a hypothetical — which is what makes a rule-weight change
    testable before it is released (FR-AI-11 applies the same discipline to
    prompts).
    """

    abuse_type: str = "typosquat"
    hosting_state: str = "unregistered"

    # Registration and infrastructure
    registered: bool = False
    registration_age_days: int | None = None
    registrant_redacted: bool = False
    has_mx: bool = False
    has_certificate: bool = False
    certificate_age_days: int | None = None
    nameserver_shared_with_open_case: bool = False
    asn_shared_with_open_case: bool = False
    high_risk_tld: bool = False
    country: str = ""

    # Page content
    resolves: bool = False
    has_login_form: bool = False
    has_password_field: bool = False
    looks_parked: bool = False
    redirects_to_legitimate: bool = False
    status_code: int | None = None

    # Similarity
    phash_distance: int | None = None
    clip_score: float | None = None
    vision_score: float | None = None
    dom_matches_reference: bool = False
    favicon_matches_reference: bool = False
    title_contains_brand: bool = False

    # Identifier shape
    confusable: bool = False
    homoglyph: bool = False
    brand_term_in_label: bool = False

    # Reputation
    reputation_verdict: str = "unknown"
    reputation_detections: int = 0

    # Social / executive (M2, FR-SOC-07)
    verified_executive_impersonation: bool = False
    actively_messaging_targets: bool = False
    #: How closely the account's display name matches the brand term, 0.0–1.0.
    #: Separate from the handle, because the pair is what distinguishes
    #: impersonation from coincidence: an unremarkable handle under a display
    #: name that copies the brand verbatim is the commonest shape there is.
    name_similarity: float | None = None
    #: The bio or description asserts that the account is the brand's own.
    claims_official_status: bool = False
    #: The bio or description solicits payment, or a direct message about one.
    solicits_payment: bool = False
    #: The account carries the platform's own verification badge. A *reduction*
    #: in confidence that this is an impersonator, not an increase — and only
    #: where the platform reports it, which most sources do not.
    platform_verified: bool | None = None
    #: Audience size, where the source reports one. None means not reported,
    #: which must not be read as zero: an unknown is not a reassurance.
    follower_count: int | None = None

    #: Severity floor inherited from the asset that produced the candidate.
    asset_severity_floor: str = ""

    @property
    def visual_match(self) -> bool:
        """Whether stage one or two of the ladder says this looks like the brand."""
        if self.phash_distance is not None and self.phash_distance <= PHASH_MATCH_DISTANCE:
            return True
        return self.clip_score is not None and self.clip_score >= 0.85

    @property
    def live(self) -> bool:
        return self.resolves and not self.looks_parked and self.status_code in (200, None)


@dataclass(slots=True)
class FactorResult:
    code: str
    label: str
    label_ar: str
    weight: int
    contribution: int
    detail: str = ""
    detail_ar: str = ""
    mandatory: bool = False
    rule_id: str | None = None


@dataclass(slots=True)
class ScoreResult:
    score: int
    score_max: int
    severity: str
    factors: list[FactorResult] = field(default_factory=list)
    #: Which mandatory rule, if any, set the floor — so the case screen can
    #: say "high because a credential form was found", not merely "high".
    floor_from: str = ""
    floor_severity: str = ""

    @property
    def explanation(self) -> list[str]:
        return [f"{f.label} ({f.contribution:+d})" for f in self.factors]


# ── Rule predicates ───────────────────────────────────────────────────────
# Each entry maps a rule code to a predicate and an optional scaler. The
# catalogue in the database holds the weight, the label and whether the rule
# is mandatory; the logic of *when it fires* lives here, because a predicate
# is code and pretending otherwise would mean storing expressions in rows and
# evaluating them, which is a far worse idea than it first appears.

Predicate = Any  # Callable[[Observation], bool]
Scaler = Any  # Callable[[Observation], float] | None


def _scale_phash(obs: Observation) -> float:
    """Full weight at distance 0, tapering to nothing at the threshold."""
    if obs.phash_distance is None:
        return 0.0
    if obs.phash_distance > PHASH_MATCH_DISTANCE:
        return 0.0
    return 1.0 - (obs.phash_distance / (PHASH_MATCH_DISTANCE + 1))


def _scale_clip(obs: Observation) -> float:
    if obs.clip_score is None or obs.clip_score < 0.7:
        return 0.0
    # 0.7 contributes nothing, 1.0 contributes fully.
    return min(1.0, (obs.clip_score - 0.7) / 0.3)


def _scale_age(obs: Observation) -> float:
    """Younger registrations weigh more; nothing after ninety days."""
    if obs.registration_age_days is None or not obs.registered:
        return 0.0
    if obs.registration_age_days <= 7:
        return 1.0
    if obs.registration_age_days >= 90:
        return 0.0
    return 1.0 - ((obs.registration_age_days - 7) / 83)


def _scale_name(obs: Observation) -> float:
    """How much of the name-similarity weight a display name earns.

    Nothing below 0.7, because below that the names are simply different and a
    partial score there would put every unrelated account on the board. From
    0.7 to 1.0 it ramps to full weight, so a verbatim copy of the brand name
    scores the whole of it and a near-miss scores proportionately.
    """
    if obs.name_similarity is None or obs.name_similarity < 0.7:
        return 0.0
    return (obs.name_similarity - 0.7) / 0.3


def _scale_followers(obs: Observation) -> float:
    """Reach, as a fraction of the weight.

    Audience size is a multiplier on harm rather than evidence of abuse: a fake
    support account with two hundred thousand followers reaches more victims
    than one with forty, and nothing else about it differs. Capped at ten
    thousand, past which more followers do not change what anybody would do
    about it.

    ``None`` scores zero and must: a source that does not report a follower
    count has not told us the account is small.
    """
    if not obs.follower_count or obs.follower_count <= 0:
        return 0.0
    return min(obs.follower_count / 10_000, 1.0)


RULES: dict[str, tuple[Predicate, Scaler]] = {
    # ── Mandatory floors ──────────────────────────────────────────────────
    # FR-SCORE-04. Both halves are required: a credential form on a page that
    # looks nothing like the brand is somebody else's login page, not abuse.
    "live_credential_form_brand_match": (
        lambda o: o.live and o.has_password_field and (o.visual_match or o.dom_matches_reference),
        None,
    ),
    # FR-SCORE-05 (M2). "Verified" and "actively messaging" are both load
    # bearing: an idle fake account is serious but is not this.
    "active_executive_impersonation": (
        lambda o: o.verified_executive_impersonation and o.actively_messaging_targets,
        None,
    ),
    # ── Page state ────────────────────────────────────────────────────────
    "live_login_form": (lambda o: o.live and o.has_login_form, None),
    "live_content": (lambda o: o.live and not o.has_login_form, None),
    "parked": (lambda o: o.looks_parked, None),
    "redirects_to_legitimate": (lambda o: o.redirects_to_legitimate, None),
    "does_not_resolve": (lambda o: o.registered and not o.resolves, None),
    # ── Similarity ────────────────────────────────────────────────────────
    "visual_phash_match": (lambda o: _scale_phash(o) > 0, _scale_phash),
    "visual_clip_match": (lambda o: _scale_clip(o) > 0, _scale_clip),
    "dom_structure_match": (lambda o: o.dom_matches_reference, None),
    "favicon_match": (lambda o: o.favicon_matches_reference, None),
    "title_contains_brand": (lambda o: o.title_contains_brand, None),
    # ── Identifier shape ──────────────────────────────────────────────────
    "confusable_identifier": (lambda o: o.confusable, None),
    "homoglyph_substitution": (lambda o: o.homoglyph, None),
    "brand_term_in_label": (lambda o: o.brand_term_in_label, None),
    "high_risk_tld": (lambda o: o.high_risk_tld, None),
    # ── Registration and infrastructure ───────────────────────────────────
    "recent_registration": (lambda o: _scale_age(o) > 0, _scale_age),
    "registrant_redacted": (lambda o: o.registered and o.registrant_redacted, None),
    "mail_exchanger_present": (lambda o: o.has_mx, None),
    "certificate_recently_issued": (
        lambda o: o.has_certificate
        and o.certificate_age_days is not None
        and o.certificate_age_days <= 14,
        None,
    ),
    "shared_nameserver_with_open_case": (lambda o: o.nameserver_shared_with_open_case, None),
    "shared_asn_with_open_case": (lambda o: o.asn_shared_with_open_case, None),
    # ── Reputation ────────────────────────────────────────────────────────
    "reputation_malicious": (lambda o: o.reputation_verdict == "malicious", None),
    "reputation_suspicious": (lambda o: o.reputation_verdict == "suspicious", None),
    # ── Social and app-store (FR-SOC-07) ──────────────────────────────────
    # These fire on a profile, where the registration and page-state rules
    # above cannot: an account has no registrar, no certificate and no DOM.
    # Without them a social finding would score almost nothing and sit below
    # the raise threshold, which is how a channel comes to look quiet.
    "display_name_matches_brand": (lambda o: _scale_name(o) > 0, _scale_name),
    "claims_official_status": (lambda o: o.claims_official_status, None),
    "solicits_payment": (lambda o: o.solicits_payment, None),
    "large_following": (lambda o: _scale_followers(o) > 0, _scale_followers),
    # A platform's own verification badge is the one signal here that argues
    # *against* impersonation, so its weight is negative in the catalogue. It
    # fires only where the platform actually reported a badge — `None` means
    # the source does not report verification at all, and an unknown must not
    # be read as a clearance.
    "platform_verified": (lambda o: o.platform_verified is True, None),
}


def evaluate(obs: Observation, *, rules: list[ScoringRule] | None = None) -> ScoreResult:
    """Score one observation and explain it."""
    catalogue = rules if rules is not None else list(
        ScoringRule.objects.filter(enabled=True)
    )

    factors: list[FactorResult] = []
    total = 0
    floor_rank: int | None = None
    floor_from = ""
    floor_severity = ""

    for rule in catalogue:
        entry = RULES.get(rule.code)
        if entry is None:
            # A rule row with no predicate is a configuration error, not a
            # reason to fail a scan. It is skipped and reported by the
            # catalogue health check rather than scored as zero, which would
            # look like a rule that simply did not fire.
            continue

        if not rule.applies_to_abuse_type(obs.abuse_type):
            continue

        predicate, scaler = entry
        if not predicate(obs):
            continue

        scale = scaler(obs) if scaler else 1.0
        contribution = int(round(rule.weight * scale))
        if contribution == 0 and not rule.mandatory:
            continue

        total += contribution
        factors.append(
            FactorResult(
                code=rule.code,
                label=rule.label,
                label_ar=rule.label_ar,
                weight=rule.weight,
                contribution=contribution,
                detail=_detail_for(rule.code, obs),
                detail_ar=_detail_ar_for(rule.code, obs),
                mandatory=rule.mandatory,
                rule_id=str(rule.pk),
            )
        )

        if rule.mandatory and rule.severity_floor:
            rank = SEVERITY_RANK[rule.severity_floor]
            if floor_rank is None or rank < floor_rank:
                floor_rank, floor_from, floor_severity = rank, rule.label, rule.severity_floor

    # The asset's own floor applies the same way a mandatory rule's does: a
    # tenant's primary login domain warrants a higher baseline than a
    # marketing microsite (FR-AST-02).
    if obs.asset_severity_floor:
        rank = SEVERITY_RANK[obs.asset_severity_floor]
        if floor_rank is None or rank < floor_rank:
            floor_rank = rank
            floor_from = "Asset severity floor"
            floor_severity = obs.asset_severity_floor

    score = max(0, min(SCORE_MAX, total))
    severity = _severity_for(score)

    if floor_rank is not None and SEVERITY_RANK[severity] > floor_rank:
        severity = SEVERITY_ORDER[floor_rank]
    else:
        floor_from, floor_severity = "", ""

    factors.sort(key=lambda f: (-f.contribution, f.code))

    return ScoreResult(
        score=score,
        score_max=SCORE_MAX,
        severity=severity,
        factors=factors,
        floor_from=floor_from,
        floor_severity=floor_severity,
    )


def _severity_for(score: int) -> str:
    for threshold, severity in THRESHOLDS:
        if score >= threshold:
            return severity
    return Severity.INFORMATIONAL


def _detail_for(code: str, obs: Observation) -> str:
    """A human-readable reason this factor fired.

    FR-SCORE-02 wants the score explained, and "recent registration (+18)"
    explains less than "registered 4 days ago". The detail is what an analyst
    reads and what ends up in a client report.
    """
    if code == "recent_registration" and obs.registration_age_days is not None:
        return f"Registered {obs.registration_age_days} day(s) ago"
    if code == "visual_phash_match" and obs.phash_distance is not None:
        return f"Perceptual hash distance {obs.phash_distance} from the brand reference"
    if code == "visual_clip_match" and obs.clip_score is not None:
        return f"Image embedding similarity {obs.clip_score:.2f}"
    if code == "certificate_recently_issued" and obs.certificate_age_days is not None:
        return f"Certificate issued {obs.certificate_age_days} day(s) ago"
    if code == "reputation_malicious":
        return f"Flagged by {obs.reputation_detections} reputation engine(s)"
    if code == "live_credential_form_brand_match":
        return "Live page presenting a credential form with brand similarity"
    if code == "active_executive_impersonation":
        return "Verified impersonation account actively messaging targets"
    if code == "shared_nameserver_with_open_case":
        return "Nameservers shared with another open case for this tenant"
    return ""


def _detail_ar_for(code: str, obs: Observation) -> str:
    if code == "recent_registration" and obs.registration_age_days is not None:
        return f"مسجَّل قبل {obs.registration_age_days} يوم"
    if code == "visual_phash_match" and obs.phash_distance is not None:
        return f"مسافة البصمة البصرية {obs.phash_distance} عن مرجع العلامة"
    if code == "visual_clip_match" and obs.clip_score is not None:
        return f"تشابه التمثيل الصوري {obs.clip_score:.2f}"
    if code == "certificate_recently_issued" and obs.certificate_age_days is not None:
        return f"صدرت الشهادة قبل {obs.certificate_age_days} يوم"
    if code == "reputation_malicious":
        return f"مُبلَّغ عنه من {obs.reputation_detections} محرك سمعة"
    if code == "live_credential_form_brand_match":
        return "صفحة فعلية تعرض نموذج بيانات دخول مع تشابه مع العلامة"
    if code == "active_executive_impersonation":
        return "حساب انتحال مؤكد يراسل أهدافاً بشكل فعلي"
    if code == "shared_nameserver_with_open_case":
        return "خوادم أسماء مشتركة مع حالة أخرى مفتوحة لهذا العميل"
    return ""


def hamming_distance(a: str, b: str) -> int:
    """Bit distance between two hex perceptual hashes.

    Returns a deliberately large number when either hash is missing or
    malformed, so an unparseable hash reads as "not similar" rather than as a
    perfect match — which is what ``int(x or 0)`` would have produced.
    """
    if not a or not b:
        return 64
    try:
        return bin(int(a, 16) ^ int(b, 16)).count("1")
    except ValueError:
        return 64
