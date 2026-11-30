"""Scoring rule administration and score explanation (FR-SCORE-02/03)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any, get_args, get_type_hints

from django.http import HttpRequest
from ninja import Body

from apps.accounts.permissions import require
from apps.common.auth import operator_scope, session_auth
from apps.common.errors import ValidationFailed
from apps.common.schemas import CamelRouter, CamelSchema

from . import services
from .models import ScoringRule

scoring_router = CamelRouter(auth=session_auth)


class RuleOut(CamelSchema):
    """Mirrors ScoringRule in frontend/src/lib/types.ts."""

    id: str
    code: str
    label: str
    label_ar: str
    weight: int
    enabled: bool
    mandatory: bool
    floor: str | None = None
    applies_to: list[str]
    description: str = ""
    updated_by: str | None = None
    updated_at: Any = None


class RulePatchIn(CamelSchema):
    weight: int | None = None
    enabled: bool | None = None


def rule_out(rule: ScoringRule) -> dict[str, Any]:
    return {
        "id": str(rule.pk),
        "code": rule.code,
        "label": rule.label,
        "labelAr": rule.label_ar,
        "weight": rule.weight,
        "enabled": rule.enabled,
        "mandatory": rule.mandatory,
        "floor": rule.severity_floor or None,
        "appliesTo": rule.applies_to_types,
        "description": rule.description,
        "updatedBy": rule.updated_by.name if rule.updated_by else None,
        "updatedAt": rule.updated_at,
    }


@scoring_router.get("/rules", response=list[RuleOut])
def list_rules(request: HttpRequest, enabled_only: bool = False):  # type: ignore[no-untyped-def]
    require("operations.view")
    return [rule_out(rule) for rule in services.list_rules(enabled_only=enabled_only)]


@scoring_router.patch("/rules/{rule_id}", response=RuleOut)
def patch_rule(request: HttpRequest, rule_id: str, payload: RulePatchIn):  # type: ignore[no-untyped-def]
    """Adjust a weight, or disable a rule.

    A mandatory rule cannot be disabled: it implements a severity floor the
    specification requires (FR-SCORE-04/05), and the refusal says so rather
    than quietly ignoring the change.
    """
    require("scoring_rule.manage")
    return rule_out(
        services.update_rule(rule_id, weight=payload.weight, enabled=payload.enabled)
    )


@scoring_router.get("/bands", response=list[dict])
def bands(request: HttpRequest):  # type: ignore[no-untyped-def]
    """The score thresholds that map a score to a severity.

    Served rather than duplicated in the frontend: the admin screen showing
    the bands has to show the ones the engine applies, and a second copy is a
    second thing to keep in step.
    """
    require("operations.view")

    from .engine import SCORE_MAX, THRESHOLDS

    rows = []
    previous_floor = SCORE_MAX
    for floor, severity in THRESHOLDS:
        rows.append(
            {
                "severity": severity,
                "from": floor,
                "to": previous_floor,
                "scoreMax": SCORE_MAX,
            }
        )
        previous_floor = floor - 1
    return rows


@scoring_router.get("/explain/{case_id}", response=dict)
def explain(request: HttpRequest, case_id: str):  # type: ignore[no-untyped-def]
    """Every factor that produced a case score (FR-SCORE-02).

    Read from the stored factors rather than recomputed, so the explanation is
    of the score the case actually carries. A recomputation would explain it
    with today's weights, which may be a different number.
    """
    require("findings.view_own_tenant")

    from apps.cases.services import get_case
    from apps.common.context import tenant_context

    with operator_scope(request, reason="score explanation"):
        case = get_case(case_id)

    with tenant_context(str(case.tenant_id)):
        case = get_case(case_id)
        finding = case.latest_finding
        factors = services.factors_for(str(finding.pk)) if finding else []

        return {
            "caseId": str(case.pk),
            "caseRef": case.ref,
            "score": case.score,
            "scoreMax": case.score_max,
            "severity": case.severity,
            "overriddenBy": (
                case.severity_overridden_by.name if case.severity_overridden_by else None
            ),
            "factors": [
                {
                    "code": f.factor_code,
                    "label": f.factor_label,
                    "labelAr": f.factor_label_ar,
                    "weight": f.weight,
                    "contribution": f.contribution,
                    "detail": f.detail,
                    "detailAr": f.detail_ar,
                    "mandatory": f.mandatory,
                }
                for f in factors
            ],
            "overrideHistory": [
                {
                    "at": o.overridden_at,
                    "from": o.from_severity,
                    "to": o.to_severity,
                    "by": o.overridden_by.name if o.overridden_by else "system",
                    "reason": o.reason,
                    "reasonAr": o.reason_ar,
                }
                for o in services.override_history(str(case.pk))
            ],
        }


@scoring_router.post("/simulate", response=dict)
def simulate(request: HttpRequest, observation: dict = Body(...)):  # type: ignore[no-untyped-def]
    """Score a hypothetical observation against the current rule catalogue.

    Exists so a weight change can be reasoned about before it is released:
    FR-SCORE-03 makes the catalogue editable, and an operator editing weights
    with no way to see the effect is one who will discover it on live cases.

    ``Body(...)`` is load bearing. django-ninja resolves a bare ``dict``
    annotation as *query* parameters, so this endpoint had never been
    callable the way it was written — it answered 422 asking for a query
    field named ``observation``, whatever was posted. Nothing had called it
    until the admin screen did.
    """
    require("scoring_rule.manage")

    from .engine import Observation, evaluate

    cleaned = _observation_from(observation)
    result = evaluate(Observation(**cleaned))

    return {
        "score": result.score,
        "scoreMax": result.score_max,
        "severity": result.severity,
        "floorFrom": result.floor_from or None,
        "floorSeverity": result.floor_severity or None,
        "factors": [
            {
                "code": f.code,
                # The rule this factor came from, so a simulation can be read
                # back to the control that changes it. The panel links every
                # factor to its rule; without the id it would have to match
                # on `code`, which is the one field a rule rename would move.
                "ruleId": f.rule_id,
                "label": f.label,
                "labelAr": f.label_ar,
                "weight": f.weight,
                "contribution": f.contribution,
                "detail": f.detail,
                "mandatory": f.mandatory,
            }
            for f in result.factors
        ],
        # Keys the engine does not know about, named rather than dropped
        # silently: a caller simulating with a field this version has never
        # heard of is getting an answer to a different question.
        "ignoredKeys": sorted(set(observation) - {_camel(k) for k in cleaned}),
    }


#: Values a checkbox or a query string may carry for a boolean field.
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


@lru_cache(maxsize=1)
def _observation_types() -> dict[str, Any]:
    """The declared type of every Observation field.

    ``get_type_hints`` rather than ``__dataclass_fields__[...].type``: this
    module is under ``from __future__ import annotations``, so the raw field
    type is the *string* ``"int | None"`` and comparing against it would be
    string matching.
    """
    from .engine import Observation

    return get_type_hints(Observation)


def _observation_from(payload: dict[str, Any]) -> dict[str, Any]:
    """Turn a posted observation into keyword arguments for ``Observation``.

    The previous version splatted the payload straight into the dataclass.
    Nothing had ever called this endpoint, so nothing had noticed that a
    dataclass does not coerce: ``{"phashDistance": "4"}`` stored the string
    and the first comparison against it raised a ``TypeError`` — a 500 for
    what is a malformed field.

    An absent or empty value is dropped rather than coerced, so the field
    keeps its default. That is the right reading of a form: a checkbox that
    was not ticked and a number nobody filled in both mean "not observed",
    and the defaults on ``Observation`` are exactly that.
    """
    types = _observation_types()
    cleaned: dict[str, Any] = {}

    for key, value in payload.items():
        name = _snake(key)
        hint = types.get(name)
        if hint is None or value is None or value == "":
            continue
        cleaned[name] = _coerce(key, value, hint)

    return cleaned


def _coerce(key: str, value: Any, hint: Any) -> Any:
    """One field, as the type the engine declared for it."""
    args = get_args(hint)
    base = next((a for a in args if a is not type(None)), hint)

    if base is bool:
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in _TRUE:
            return True
        if text in _FALSE:
            return False
        raise ValidationFailed(
            f"{key} is a yes-or-no observation; {value!r} is neither.",
            message_ar="هذه الملاحظة إجابتها نعم أو لا فقط.",
            field=key,
        )

    if base is int or base is float:
        # bool is a subclass of int, and `True` as a distance is a mistake
        # worth naming rather than scoring as 1.
        if isinstance(value, bool):
            raise ValidationFailed(
                f"{key} is a number, not a yes-or-no observation.",
                message_ar="هذه الملاحظة رقم وليست نعم أو لا.",
                field=key,
            )
        try:
            return base(str(value).strip())
        except (TypeError, ValueError):
            raise ValidationFailed(
                f"{key} must be a number; {value!r} is not one.",
                message_ar="يجب أن تكون هذه الملاحظة رقمًا.",
                field=key,
            ) from None

    return str(value)


def _snake(name: str) -> str:
    out: list[str] = []
    for char in name:
        if char.isupper():
            out.append("_")
            out.append(char.lower())
        else:
            out.append(char)
    return "".join(out)


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(word.capitalize() for word in rest)
