"""Redaction before inference (FR-AI-08).

Personal data and credentials are tokenised before any prompt leaves the
process, and re-hydrated locally after the response returns. Replacement is a
stable token — ``[[PERSON_1]]`` — so the model can still reason about
relationships without seeing the value.

**This is not claimed to be airtight.** The SOW itself notes that redaction
pipelines are hard to make airtight, and `AI_Options_Paper.md` positions
redaction as defence in depth *behind* the primary control, which is the
choice of inference location. What this module guarantees is narrower and
still worth having: the high-confidence, high-harm patterns — credentials,
card numbers, national identifiers, IBANs, emails, phone numbers — do not
leave the process, and a tenant can add its own deny list.

The production design (ADR, Architecture §7.4) is a named-entity recogniser
(Microsoft Presidio) plus these pattern rules plus a per-tenant deny list.
Presidio is a heavy dependency with a model download, so the pattern and
deny-list halves are implemented here and the NER stage is a drop-in at
:func:`_ner_entities` when the operator is ready to carry that weight. The
code says so rather than implying coverage it does not have.

Ordering matters: the longest and most specific patterns run first, so a card
number is not partially consumed by the phone-number rule and left
recognisable.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

#: (entity, compiled pattern). Order is significant — see the module docstring.
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    # Credentials first: a leaked password is the highest-harm item here, and
    # a password that looks like an email must be caught as a credential.
    (
        "CREDENTIAL",
        re.compile(
            r"(?i)\b(?:pass(?:word|wd)?|pwd|secret|token|api[_-]?key|bearer|"
            r"authorization|auth[_-]?token|session[_-]?id)\b\s*[:=]\s*"
            r"(?P<value>[^\s,;&\"'<>]{4,200})"
        ),
    ),
    # Private key blocks, which must never be forwarded in any form.
    (
        "PRIVATE_KEY",
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
            re.DOTALL,
        ),
    ),
    (
        "JWT",
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    ),
    # IBAN before card and national id: a Saudi IBAN is 24 characters and
    # would otherwise be clipped by the shorter numeric rules.
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")),
    # 13–19 digits with optional separators, i.e. card-shaped.
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,19}\b")),
    # Saudi national id / iqama: ten digits beginning 1 or 2.
    ("NATIONAL_ID", re.compile(r"\b[12]\d{9}\b")),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    # Saudi mobile in local and international forms, plus generic E.164.
    (
        "PHONE",
        re.compile(r"(?:\+966|00966|966)\s?5\d{8}\b|\b05\d{8}\b|\+\d{8,15}\b"),
    ),
]

#: Entity labels that are redacted but never re-hydrated. A credential has no
#: legitimate use downstream, so putting it back would reintroduce exactly the
#: value we removed — into a case screen, a report or an audit record.
NEVER_REHYDRATE = frozenset({"CREDENTIAL", "PRIVATE_KEY", "JWT"})

TOKEN_PATTERN = re.compile(r"\[\[([A-Z_]+)_(\d+)\]\]")


def redact(
    text: str, *, deny_list: Iterable[str] = ()
) -> tuple[str, dict[str, str], dict[str, int]]:
    """Tokenise sensitive values in ``text``.

    Returns the redacted text, a token→original mapping for re-hydration, and
    a count per entity type. The counts are recorded on the invocation so
    that "redaction ran and found nothing" is distinguishable from "redaction
    did not run" — which matters, because FR-AI-08 makes it mandatory.

    The same value always gets the same token within one call, so a model can
    see that two mentions refer to one person.
    """
    if not text:
        return "", {}, {}

    mapping: dict[str, str] = {}
    reverse: dict[str, str] = {}
    counts: dict[str, int] = {}
    redacted = text

    def token_for(entity: str, value: str) -> str:
        if value in reverse:
            return reverse[value]
        counts[entity] = counts.get(entity, 0) + 1
        token = f"[[{entity}_{counts[entity]}]]"
        mapping[token] = value
        reverse[value] = token
        return token

    # Tenant deny list first: an internal asset name may be an ordinary word
    # that no pattern would ever match (Architecture §7.4).
    for term in deny_list:
        cleaned = term.strip()
        if len(cleaned) < 3:
            continue
        pattern = re.compile(rf"\b{re.escape(cleaned)}\b", re.IGNORECASE)

        def replace_denied(match: re.Match[str]) -> str:
            return token_for("INTERNAL", match.group(0))

        redacted = pattern.sub(replace_denied, redacted)

    for entity, pattern in PATTERNS:
        # Only the CREDENTIAL pattern carries a `value` group: it matches the
        # key and the value together so that the redacted text still reads as
        # "password: [[CREDENTIAL_1]]", but only the value is secret.
        has_value_group = "value" in pattern.groupindex

        def replace(
            match: re.Match[str], entity: str = entity, use_group: bool = has_value_group
        ) -> str:
            whole = match.group(0)
            value = match.group("value") if use_group else whole
            if not value:
                value = whole

            token = token_for(entity, value)
            return whole.replace(value, token) if value in whole else token

        redacted = pattern.sub(replace, redacted)

    for entity in _ner_entities(text):
        # Reserved for the Presidio stage. Returns nothing today.
        redacted = redacted.replace(entity, token_for("PERSON", entity))

    return redacted, mapping, counts


def _ner_entities(text: str) -> list[str]:
    """Named entities from a recogniser. Not yet enabled.

    The production design calls for Microsoft Presidio here, to catch person
    names and organisations that no regular expression can. It is deliberately
    not wired up: it carries a spaCy model download that the current
    deployment budget (A-04) does not have room for, and claiming NER coverage
    we do not have would be worse than naming the gap.

    When it is enabled, this returns the entity strings and the caller
    tokenises them as PERSON — no other change is needed.
    """
    return []


def rehydrate(payload: Any, mapping: dict[str, str]) -> Any:
    """Put original values back, locally, after the response returns.

    Walks the parsed structure rather than operating on the raw string, so a
    token the model moved into a different field is still restored.

    Credentials and keys are *not* restored (:data:`NEVER_REHYDRATE`): if a
    model echoed a password token back, substituting the real password into a
    case note would reintroduce the value into the very records we removed it
    from.
    """
    if not mapping:
        return payload

    restorable = {
        token: value
        for token, value in mapping.items()
        if (match := TOKEN_PATTERN.fullmatch(token)) and match.group(1) not in NEVER_REHYDRATE
    }
    if not restorable:
        return payload

    return _walk(payload, restorable)


def _walk(node: Any, mapping: dict[str, str]) -> Any:
    if isinstance(node, str):
        result = node
        for token, value in mapping.items():
            if token in result:
                result = result.replace(token, value)
        return result
    if isinstance(node, list):
        return [_walk(item, mapping) for item in node]
    if isinstance(node, dict):
        return {key: _walk(value, mapping) for key, value in node.items()}
    return node


def tenant_deny_list(tenant_id: str) -> list[str]:
    """Per-tenant terms that must never leave the process.

    Built from the tenant's own asset values and executive names: an internal
    hostname or a named executive is sensitive for that tenant specifically,
    and no general pattern would ever recognise it.
    """
    from apps.assets.models import Asset, Executive

    terms: list[str] = []
    terms += [
        a.normalised_value
        for a in Asset.objects.for_tenant(tenant_id).only("normalised_value")
    ]
    for executive in Executive.objects.for_tenant(tenant_id).only("name", "name_ar"):
        terms += [executive.name, executive.name_ar]

    return [t for t in terms if t and len(t) >= 3]


def assert_redacted(text: str) -> None:
    """Fail loudly if obviously sensitive material survived redaction.

    A defence-in-depth check for the tests and for the assembler, not a
    substitute for redaction. It looks for the highest-harm shapes only, on
    the principle that a check which cannot be made reliable for everything
    should at least be reliable for something.
    """
    for entity in ("PRIVATE_KEY", "JWT", "CARD", "IBAN", "NATIONAL_ID"):
        pattern = dict(PATTERNS)[entity]
        if pattern.search(text):
            raise ValueError(
                f"Refusing to send a prompt: {entity} material survived redaction"
            )
