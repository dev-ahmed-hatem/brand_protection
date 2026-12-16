"""Classifying a provider's reply, independent of how it arrived.

Shared by the mock and the live transport. ``adapters/mail/base.py`` puts
classification on the transport rather than in the comms service because
*threading* differs between transports — Graph can use its own conversation id
where IMAP has only ``In-Reply-To`` and ``References`` — but the question of
what a reply *means* does not. Keeping one implementation means a demonstration
and a deployment reach the same verdict on the same words, which is the whole
value of having exercised this path against the mock.

Keyword matching, openly. A deployment may later put a model behind the same
function; the interface is unchanged either way, and the agent layer already
exists for exactly that kind of call.

**``ambiguous`` is a first-class answer, not a fallback.** AC-M3-08 requires an
unclear reply to be routed to a human *instead of being guessed*, and the two
cases that matter are opposite outcomes: a reply carrying language for both
removal and refusal must not be resolved by whichever phrase list happens to be
longer. So two intents equally supported is ambiguous by construction, and no
recognised outcome language at all is ambiguous with low confidence rather than
being read as a bare acknowledgement.
"""

from __future__ import annotations

from adapters.mail.base import InboundMail, IntentVerdict

#: Phrase sets per intent, lower-cased. Drawn from what abuse desks actually
#: write; checked by how many phrases appear rather than by first match, so one
#: incidental word does not outweigh a sentence.
SIGNALS: dict[str, tuple[str, ...]] = {
    "removed": (
        "has been removed", "been suspended", "taken down", "now closed",
        "content removed", "account suspended", "disabled the",
        "has been disabled", "no longer resolves", "domain has been placed on hold",
        "clienthold", "serverhold",
    ),
    "rejected": (
        "does not violate", "will not be taking action", "no action",
        "declined", "unable to action", "outside the scope",
        "not able to assist", "does not fall within", "insufficient evidence",
    ),
    "more_info": (
        "require additional", "please provide", "further information",
        "proof of", "statement of authority", "need more",
        "additional documentation", "cannot process without",
    ),
    "acknowledgement": (
        "thank you for your report", "has been logged", "will review",
        "received your report", "ticket", "reference number",
        "case number", "under investigation",
    ),
}

#: Phrases that identify a message as machine-generated when no header does.
#: Kept separate from ``SIGNALS`` because an auto-reply is not an outcome — it
#: is the absence of one, and threading it onto a takedown as a provider
#: response would move a case on no human reply at all.
AUTO_REPLY_PHRASES: tuple[str, ...] = (
    "automated response",
    "do not reply",
    "auto-reply",
    "automatic reply",
    "out of office",
    "away from the office",
    "undeliverable",
    "delivery status notification",
    "mail delivery failed",
)


def looks_automated(subject: str, body: str) -> bool:
    """Whether the text reads as machine-generated.

    The header check is the transport's job and comes first; this is the
    fallback for a sender that sets none, which is common enough that treating
    its absence as "a person replied" would move cases on vacation responders.
    """
    text = f"{subject}\n{body}".lower()
    return any(phrase in text for phrase in AUTO_REPLY_PHRASES)


def classify_text(
    *, subject: str, body: str, is_auto_reply: bool = False
) -> IntentVerdict:
    """What a reply means, from its words.

    Separated from :func:`classify` so a caller holding text rather than an
    :class:`InboundMail` — a test, or a reply pasted in by an analyst — reaches
    the same verdict by the same route.
    """
    text = f"{subject}\n{body}".lower()

    if is_auto_reply or looks_automated(subject, body):
        return IntentVerdict(
            intent="auto_reply",
            confidence=0.95,
            reason="Message identifies itself as an automated response",
            reason_ar="الرسالة تُعرّف نفسها كرد آلي",
        )

    scores = {
        intent: sum(1 for phrase in phrases if phrase in text)
        for intent, phrases in SIGNALS.items()
    }
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_intent, best_score = ranked[0]
    runner_up_intent, runner_up = ranked[1] if len(ranked) > 1 else ("", 0)

    if best_score == 0:
        return IntentVerdict(
            intent="ambiguous",
            confidence=0.2,
            reason=(
                "No recognised outcome language. The reply does not state "
                "whether the content was removed, refused, or is still "
                "under review."
            ),
            reason_ar=(
                "لا توجد صياغة واضحة للنتيجة. الرد لا يوضح ما إذا كان المحتوى "
                "قد أُزيل أو رُفض الطلب أو ما زال قيد المراجعة."
            ),
        )

    # Two intents equally supported is exactly the case that must not be
    # guessed: "removed" and "rejected" are opposite outcomes.
    if best_score == runner_up:
        return IntentVerdict(
            intent="ambiguous",
            confidence=0.45,
            reason=(
                f"The reply carries language for more than one outcome "
                f"({best_intent} and {runner_up_intent}); a person should read it."
            ),
            reason_ar="يحتمل الرد أكثر من نتيجة؛ يحتاج إلى مراجعة بشرية.",
        )

    reasons = {
        "removed": (
            "Reply states the content has been removed or suspended",
            "يفيد الرد بأن المحتوى قد أُزيل أو عُلّق",
        ),
        "rejected": (
            "Reply declines to act on the request",
            "يرفض الرد اتخاذ إجراء بشأن الطلب",
        ),
        "more_info": (
            "Reply asks for further information before acting",
            "يطلب الرد معلومات إضافية قبل اتخاذ إجراء",
        ),
        "acknowledgement": (
            "Reply acknowledges receipt without stating an outcome",
            "يؤكد الرد الاستلام دون بيان النتيجة",
        ),
    }
    reason, reason_ar = reasons[best_intent]

    return IntentVerdict(
        intent=best_intent,
        confidence=round(min(0.95, 0.55 + 0.15 * best_score), 2),
        reason=reason,
        reason_ar=reason_ar,
    )


def classify(mail: InboundMail) -> IntentVerdict:
    """What one received message means."""
    return classify_text(
        subject=mail.subject, body=mail.body, is_auto_reply=mail.is_auto_reply
    )
