"""Output schemas and validation (FR-AI-09).

Output is validated against a declared schema; invalid output is retried a
bounded number of times and then the finding is routed to human review and
flagged. This module holds the schemas and the validator.

The validator is written by hand rather than pulled from ``jsonschema``. Two
reasons, and the second is the real one: the schemas here are small and
closed, so a full JSON Schema engine is a dependency earning very little; and
the validation messages need to be specific enough to be useful in an audit
record — "claims[2].cites must be a list of evidence ids" tells a prompt
author what to change, where a generic schema error does not.

Validation is strict about the thing that matters most. A fact claim with no
citation is *accepted* by the schema but counted as an unsupported claim
(FR-AI-11), because rejecting it would make the model's honest failure
invisible; a claim with a citation that is not one of the evidence ids the
model was shown is *rejected*, because that is a fabricated reference.
"""

from __future__ import annotations

from typing import Any

from apps.common.enums import AbuseType, AgentKind, CaseState, Severity

_CLAIM_SCHEMA: dict[str, Any] = {
    "type": "array",
    "items": {
        "type": "object",
        "required": ["kind", "text"],
        "properties": {
            "kind": {"enum": ["fact", "inference"]},
            "text": {"type": "string"},
            "textAr": {"type": "string"},
            "cites": {"type": "array", "items": {"type": "string"}},
        },
    },
}

SCHEMAS: dict[str, dict[str, Any]] = {
    AgentKind.TRIAGE: {
        "title": "triage_output",
        "type": "object",
        "required": ["abuseType", "proposedSeverity", "confidence", "claims"],
        "properties": {
            "abuseType": {"enum": list(AbuseType.values)},
            "proposedSeverity": {"enum": list(Severity.values)},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "duplicateOf": {"type": ["string", "null"]},
            "claims": _CLAIM_SCHEMA,
            "scoreFactorNotes": {"type": "array", "items": {"type": "string"}},
        },
    },
    AgentKind.INVESTIGATION: {
        "title": "investigation_output",
        "type": "object",
        "required": ["summary", "confidence", "claims"],
        "properties": {
            "summary": {"type": "string"},
            "summaryAr": {"type": "string"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "claims": _CLAIM_SCHEMA,
            "relatedCases": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["attribute", "confidence"],
                    "properties": {
                        "attribute": {"type": "string"},
                        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                        "note": {"type": "string"},
                    },
                },
            },
            "nextSteps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["text"],
                    "properties": {
                        "text": {"type": "string"},
                        "textAr": {"type": "string"},
                    },
                },
            },
        },
    },
    AgentKind.TAKEDOWN: {
        "title": "takedown_output",
        "type": "object",
        "required": ["subject", "body", "confidence"],
        "properties": {
            "subject": {"type": "string"},
            "subjectAr": {"type": "string"},
            "body": {"type": "string"},
            "bodyAr": {"type": "string"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "reportingParty": {"type": "object"},
            "evidenceManifestRefs": {"type": "array", "items": {"type": "string"}},
            "redactedEntities": {"type": "object"},
        },
    },
    AgentKind.REPORTING: {
        "title": "reporting_output",
        "type": "object",
        "required": ["executiveSummary", "confidence"],
        "properties": {
            "executiveSummary": {"type": "string"},
            "executiveSummaryAr": {"type": "string"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            # FR-AI-05 — the separation is structural, so the schema has two
            # separate arrays rather than one array with a flag. A flag can be
            # dropped in rendering; two arrays cannot be merged by accident.
            "confirmedFindings": {"type": "array", "items": {"type": "object"}},
            "unconfirmedItems": {"type": "array", "items": {"type": "object"}},
        },
    },
    AgentKind.SEARCH: {
        "title": "search_output",
        "type": "object",
        "required": ["filter"],
        "properties": {
            # FR-AI-03 — a constrained filter expression, never SQL. The
            # closed property set is the constraint.
            "filter": {
                "type": "object",
                "properties": {
                    "severities": {
                        "type": "array",
                        "items": {"enum": list(Severity.values)},
                    },
                    "states": {
                        "type": "array",
                        "items": {"enum": list(CaseState.values)},
                    },
                    "abuseTypes": {
                        "type": "array",
                        "items": {"enum": list(AbuseType.values)},
                    },
                    "openOnly": {"type": "boolean"},
                    "q": {"type": "string"},
                    "sinceDays": {"type": "integer", "minimum": 1, "maximum": 3650},
                },
            },
            "interpretation": {"type": "string"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        },
    },
}


def validate_output(
    kind: str, payload: Any, *, allowed_refs: list[str] | None = None
) -> tuple[bool, dict[str, Any] | None, str]:
    """Validate agent output against its schema.

    Returns ``(valid, payload, error)``. On failure the payload is None, so a
    caller cannot accidentally use partially valid output — which is the
    failure mode FR-AI-09 is guarding against.
    """
    schema = SCHEMAS.get(kind)
    if schema is None:
        return False, None, f"no schema declared for agent kind {kind!r}"

    if payload is None:
        return False, None, "output was not parseable as JSON"

    if not isinstance(payload, dict):
        return False, None, f"output must be an object, got {type(payload).__name__}"

    errors = _validate_object(payload, schema, path="")

    if allowed_refs is not None:
        errors.extend(_validate_citations(payload, allowed_refs))

    if errors:
        return False, None, "; ".join(errors[:6])

    return True, payload, ""


def _validate_object(value: Any, schema: dict[str, Any], *, path: str) -> list[str]:
    errors: list[str] = []
    where = path or "output"

    expected = schema.get("type")
    if expected and not _type_matches(value, expected):
        return [f"{where} must be {expected}, got {type(value).__name__}"]

    if "enum" in schema and value not in schema["enum"]:
        allowed = ", ".join(str(v) for v in schema["enum"][:8])
        return [f"{where} must be one of [{allowed}], got {value!r}"]

    if expected == "object" or (expected is None and isinstance(value, dict)):
        for field in schema.get("required", []):
            if field not in value or value[field] in (None, ""):
                errors.append(f"{where}.{field} is required")

        for field, sub in (schema.get("properties") or {}).items():
            if field in value and value[field] is not None:
                errors.extend(
                    _validate_object(value[field], sub, path=f"{where}.{field}")
                )

    if expected == "array" and isinstance(value, list):
        item_schema = schema.get("items")
        if item_schema:
            for index, item in enumerate(value):
                errors.extend(
                    _validate_object(item, item_schema, path=f"{where}[{index}]")
                )

    if expected in {"number", "integer"} and (
        isinstance(value, int | float) and not isinstance(value, bool)
    ):
        minimum, maximum = schema.get("minimum"), schema.get("maximum")
        if minimum is not None and value < minimum:
            errors.append(f"{where} must be at least {minimum}, got {value}")
        if maximum is not None and value > maximum:
            errors.append(f"{where} must be at most {maximum}, got {value}")

    return errors


def _type_matches(value: Any, expected: Any) -> bool:
    if isinstance(expected, list):
        return any(_type_matches(value, option) for option in expected)

    checks = {
        "object": dict,
        "array": list,
        "string": str,
        "boolean": bool,
    }
    if expected == "null":
        return value is None
    if expected == "number":
        return isinstance(value, int | float) and not isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)

    python_type = checks.get(expected)
    if python_type is None:
        return True
    if python_type is not bool and isinstance(value, bool):
        # A boolean is an int in Python; it is not a string or an object.
        return False
    return isinstance(value, python_type)


def _validate_citations(payload: dict[str, Any], allowed_refs: list[str]) -> list[str]:
    """Reject a citation to an evidence id the model was not shown.

    A fabricated reference is worse than no reference: it reads as support and
    is not. An *absent* citation on a fact claim is a different matter — that
    is counted as an unsupported claim (FR-AI-11) rather than rejected, so the
    model's honest failure stays visible instead of being retried away.
    """
    permitted = set(allowed_refs)
    errors: list[str] = []

    for index, claim in enumerate(payload.get("claims") or []):
        if not isinstance(claim, dict):
            continue
        for ref in claim.get("cites") or []:
            if str(ref) not in permitted:
                errors.append(
                    f"claims[{index}].cites references {ref!r}, which was not "
                    "among the evidence provided"
                )

    return errors


def unsupported_claims(payload: dict[str, Any]) -> list[int]:
    """Indices of factual claims citing nothing. The FR-AI-11 numerator."""
    return [
        index
        for index, claim in enumerate(payload.get("claims") or [])
        if isinstance(claim, dict)
        and claim.get("kind") == "fact"
        and not (claim.get("cites") or [])
    ]
