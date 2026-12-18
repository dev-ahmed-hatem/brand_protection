"""Scoring service layer: applying scores, overrides and rule administration."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.common.context import current_principal
from apps.common.enums import SEVERITY_RANK, Severity
from apps.common.errors import NotFound, ValidationFailed

from .engine import SCORE_MAX, Observation, ScoreResult, evaluate
from .models import ScoreFactor, ScoringRule, SeverityOverride

#: The catalogue the platform ships with. Loaded by `seed_scoring_rules`,
#: which is idempotent — weights an operator has tuned are left alone.
#:
#: (code, label, label_ar, weight, mandatory, severity_floor)
DEFAULT_RULES: list[tuple[str, str, str, int, bool, str]] = [
    # Mandatory floors
    ("live_credential_form_brand_match",
     "Live credential form matching the brand",
     "نموذج بيانات دخول فعلي مشابه للعلامة", 45, True, Severity.HIGH),
    ("active_executive_impersonation",
     "Active executive impersonation",
     "انتحال فعلي لشخصية تنفيذية", 50, True, Severity.CRITICAL),
    # Page state
    ("live_login_form", "Live login form present", "وجود نموذج دخول فعلي", 22, False, ""),
    ("live_content", "Live content served", "محتوى فعلي معروض", 8, False, ""),
    ("parked", "Domain parked", "نطاق موقوف", -6, False, ""),
    ("redirects_to_legitimate",
     "Redirects to the legitimate site", "يحوّل إلى الموقع الرسمي", -14, False, ""),
    ("does_not_resolve",
     "Registered but not resolving", "مسجَّل دون استجابة", -4, False, ""),
    # Similarity
    ("visual_phash_match",
     "Visual match to brand reference", "تشابه بصري مع مرجع العلامة", 20, False, ""),
    ("visual_clip_match",
     "Image embedding similarity", "تشابه في التمثيل الصوري", 14, False, ""),
    ("dom_structure_match",
     "Page structure matches reference login",
     "بنية الصفحة تطابق صفحة الدخول المرجعية", 16, False, ""),
    ("favicon_match", "Favicon matches the brand", "أيقونة الموقع تطابق العلامة", 8, False, ""),
    ("title_contains_brand",
     "Page title contains the brand name", "عنوان الصفحة يحتوي اسم العلامة", 6, False, ""),
    # Identifier shape
    ("confusable_identifier",
     "Confusable characters in the identifier", "أحرف مضللة في المعرّف", 14, False, ""),
    ("homoglyph_substitution",
     "Homoglyph substitution", "استبدال بحروف متشابهة", 16, False, ""),
    ("brand_term_in_label",
     "Brand term inside the domain label", "اسم العلامة داخل النطاق", 10, False, ""),
    ("high_risk_tld", "High-risk top-level domain", "امتداد عالي الخطورة", 6, False, ""),
    # Registration and infrastructure
    ("recent_registration", "Recently registered", "تسجيل حديث", 18, False, ""),
    ("registrant_redacted", "Registrant details redacted", "بيانات المُسجّل محجوبة", 4, False, ""),
    ("mail_exchanger_present",
     "Mail exchanger configured", "إعداد خادم بريد", 9, False, ""),
    ("certificate_recently_issued",
     "Certificate issued recently", "شهادة صدرت حديثاً", 10, False, ""),
    ("shared_nameserver_with_open_case",
     "Shares nameservers with an open case", "خوادم أسماء مشتركة مع حالة مفتوحة", 12, False, ""),
    ("shared_asn_with_open_case",
     "Shares hosting ASN with an open case", "شبكة استضافة مشتركة مع حالة مفتوحة", 7, False, ""),
    # Reputation
    ("reputation_malicious",
     "Flagged malicious by reputation sources", "مُصنَّف ضاراً من مصادر السمعة", 15, False, ""),
    ("reputation_suspicious",
     "Flagged suspicious by reputation sources", "مُصنَّف مشتبهاً به من مصادر السمعة", 7, False, ""),
    # Social and app-store (FR-SOC-07). Weighted higher than their domain
    # counterparts because a profile offers fewer signals in total: there is no
    # registrar, no certificate and no DOM to compare, so the few that exist
    # have to carry the score or every social finding sits under the threshold.
    ("display_name_matches_brand",
     "Display name matches the brand", "الاسم المعروض مطابق للعلامة", 22, False, ""),
    ("claims_official_status",
     "Claims to be the official account", "يدّعي أنه الحساب الرسمي", 20, False, ""),
    ("solicits_payment",
     "Solicits payment or direct contact", "يطلب الدفع أو التواصل المباشر", 18, False, ""),
    ("large_following",
     "Reaches a large audience", "يصل إلى جمهور كبير", 10, False, ""),
    # Negative on purpose: the platform's own badge is the single piece of
    # evidence on a profile that argues the account is who it says it is.
    ("platform_verified",
     "Carries the platform verification badge", "يحمل شارة التوثيق من المنصة", -25, False, ""),
]


def seed_scoring_rules() -> int:
    """Install any missing default rules. Idempotent.

    Only creates; never updates. A weight an operator has tuned is a decision
    they made and recorded (FR-SCORE-03), and a deploy that silently reset it
    would be the kind of bug nobody finds for a month.
    """
    created = 0
    for code, label, label_ar, weight, mandatory, floor in DEFAULT_RULES:
        _, made = ScoringRule.objects.get_or_create(
            code=code,
            defaults={
                "label": label,
                "label_ar": label_ar,
                "weight": weight,
                "mandatory": mandatory,
                "severity_floor": floor,
                "enabled": True,
            },
        )
        created += int(made)
    return created


def list_rules(*, enabled_only: bool = False) -> list[ScoringRule]:
    qs = ScoringRule.objects.all()
    if enabled_only:
        qs = qs.filter(enabled=True)
    return list(qs)


#: A weight is points on a 0-100 scale, so this is already far wider than any
#: rule in the catalogue needs. It exists because the score is clamped: a
#: weight of 10,000 does not fail, it quietly pins every matching case to 100
#: and the mistake is invisible until somebody asks why everything is
#: critical. Negative weights are deliberate — "redirects to the legitimate
#: site" subtracts.
WEIGHT_LIMIT = 100


def update_rule(
    rule_id: str, *, weight: int | None = None, enabled: bool | None = None
) -> ScoringRule:
    """Adjust a rule, refusing to disable a mandatory one (FR-SCORE-04/05).

    Changing a weight changes what is scored *next*. Findings already scored
    keep the score they were given and the factors that explain it, which is
    why `explain` reads stored factors rather than recomputing: a case must
    stay explicable in the terms it was actually judged by. The admin screen
    says so beside the field.
    """
    rule = ScoringRule.objects.filter(pk=rule_id).first()
    if rule is None:
        raise NotFound(f"No scoring rule with id {rule_id}")

    before = f"weight={rule.weight}, enabled={rule.enabled}"

    if enabled is False and rule.mandatory:
        raise ValidationFailed(
            f"{rule.label} is a mandatory rule and cannot be disabled. It "
            "implements a severity floor the specification requires.",
            message_ar="هذه قاعدة إلزامية ولا يمكن تعطيلها.",
            field="enabled",
        )

    if weight is not None and abs(weight) > WEIGHT_LIMIT:
        raise ValidationFailed(
            f"A weight is points on a 0-{SCORE_MAX} score, so it has to sit "
            f"between -{WEIGHT_LIMIT} and {WEIGHT_LIMIT}. The score is clamped, "
            "so a larger number would not raise an error — it would quietly "
            "pin every matching case to the maximum.",
            message_ar=(
                f"الوزن نقاط على مقياس من ٠ إلى {SCORE_MAX}، فيجب أن يقع بين "
                f"-{WEIGHT_LIMIT} و{WEIGHT_LIMIT}."
            ),
            field="weight",
        )

    if weight is not None:
        rule.weight = weight
    if enabled is not None:
        rule.enabled = enabled

    principal = current_principal()
    rule.updated_by_id = principal.actor_id if principal.actor_type == "user" else None
    rule.save(update_fields=["weight", "enabled", "updated_by", "updated_at"])

    from apps.audit.services import record

    record(
        category="config",
        action="scoring_rule.updated",
        action_ar="تعديل قاعدة التقييم",
        object_type="scoring_rule",
        object_id=str(rule.pk),
        before=before,
        after=f"weight={rule.weight}, enabled={rule.enabled}",
    )
    return rule


# ── Applying a score ──────────────────────────────────────────────────────


@transaction.atomic
def apply_score(finding, observation: Observation) -> ScoreResult:
    """Score a finding and persist its factors.

    Factors are replaced rather than appended on a re-score, because they
    explain the *current* score. The history of what the score used to be
    lives in the case timeline and the audit trail.
    """
    result = evaluate(observation)

    ScoreFactor.objects.filter(finding=finding).delete()
    ScoreFactor.objects.bulk_create(
        [
            ScoreFactor(
                tenant_id=finding.tenant_id,
                finding=finding,
                rule_id=factor.rule_id,
                factor_code=factor.code,
                factor_label=factor.label,
                factor_label_ar=factor.label_ar,
                weight=factor.weight,
                contribution=factor.contribution,
                detail=factor.detail,
                detail_ar=factor.detail_ar,
                mandatory=factor.mandatory,
                computed_at=timezone.now(),
            )
            for factor in result.factors
        ]
    )

    finding.score = result.score
    finding.score_max = result.score_max
    finding.severity = result.severity
    finding.save(update_fields=["score", "score_max", "severity", "updated_at"])

    return result


def factors_for(finding_id: str) -> list[ScoreFactor]:
    return list(
        ScoreFactor.objects.filter(finding_id=finding_id).order_by("-contribution")
    )


# ── Manual override (FR-SCORE-06) ─────────────────────────────────────────


@transaction.atomic
def override_severity(case, *, severity: str, reason: str, reason_ar: str = "") -> SeverityOverride:
    """Change a case severity by hand, recording actor, values and reason.

    The reason is mandatory, which FR-SCORE-06 requires. It is enforced here
    rather than at the API boundary so a bulk action or a management command
    cannot bypass it.
    """
    if severity not in SEVERITY_RANK:
        raise ValidationFailed(f"Unknown severity {severity}", field="severity")
    if not reason.strip():
        raise ValidationFailed(
            "A severity override must record why.",
            message_ar="يجب تسجيل سبب تغيير مستوى الخطورة.",
            field="reason",
        )
    if severity == case.severity:
        raise ValidationFailed(
            f"This case is already {severity}.",
            message_ar="الحالة بهذا المستوى بالفعل.",
            field="severity",
        )

    principal = current_principal()
    actor_id = principal.actor_id if principal.actor_type == "user" else None
    before = case.severity

    override = SeverityOverride.objects.create(
        tenant_id=case.tenant_id,
        case=case,
        from_severity=before,
        to_severity=severity,
        reason=reason,
        reason_ar=reason_ar,
        overridden_by_id=actor_id,
    )

    case.severity = severity
    case.severity_overridden_by_id = actor_id
    case.save(update_fields=["severity", "severity_overridden_by", "updated_at"])

    from apps.cases.services import log_event

    log_event(
        case,
        action="Severity overridden",
        action_ar="تغيير مستوى الخطورة",
        reason=reason,
        reason_ar=reason_ar,
        detail={"from": before, "to": severity},
    )

    from apps.audit.services import record

    record(
        category="case",
        action="case.severity_overridden",
        action_ar="تغيير مستوى خطورة الحالة",
        object_type="case",
        object_id=str(case.pk),
        tenant_id=str(case.tenant_id),
        before=before,
        after=severity,
        detail={"reason": reason},
    )

    from apps.integrations.services import emit_event

    emit_event(
        "finding.severity_changed",
        tenant_id=str(case.tenant_id),
        object_id=str(case.pk),
        payload={"caseRef": case.ref, "from": before, "to": severity},
    )

    return override


def override_history(case_id: str) -> list[SeverityOverride]:
    return list(
        SeverityOverride.objects.filter(case_id=case_id)
        .select_related("overridden_by")
        .order_by("-overridden_at")
    )
