"""Mock mail transport: a dev outbox plus synthetic provider replies.

Sending records to an in-process outbox and returns a real Message-ID, so
threading is genuinely exercised: the id handed back is the id a later reply
is threaded against, exactly as with a real transport.

Replies are where the useful part is. :meth:`MockMailTransport.poll` can
synthesise a provider response to a submission it has seen, drawn from the
distribution real abuse desks actually produce — acknowledgement, removal,
rejection, a request for more information, an auto-responder, and a
deliberately vague reply that classification must route to a human rather than
guess at (AC-M3-08). Without that last category the ambiguous-reply queue
would never have anything in it, and the review-queue screen would be a claim
rather than a demonstration.

Classification is keyword-based and says so. It is not a model and is not
pretending to be one; it returns a confidence, and anything under the
threshold goes to a person.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.utils import timezone

from adapters.base import AdapterHealth, MockCallLog, rng_for, seed_for
from adapters.mail.base import (
    BaseMailTransport,
    InboundMail,
    IntentVerdict,
    OutboundMail,
    SendResult,
)

#: Reply archetypes with their weights, and the text each produces. Weighted
#: from what abuse desks really send: most acknowledge, a minority act
#: quickly, and a meaningful slice answer in a way nobody can act on.
REPLY_ARCHETYPES: list[tuple[str, float]] = [
    ("acknowledgement", 0.30),
    ("removed", 0.22),
    ("more_info", 0.16),
    ("rejected", 0.12),
    ("auto_reply", 0.10),
    ("vague", 0.10),
]

REPLY_BODIES: dict[str, tuple[str, str]] = {
    "acknowledgement": (
        "Thank you for your report. We have logged it as ticket {ticket} and "
        "our abuse team will review the content within 2 business days.",
        "Abuse report received — {ticket}",
    ),
    "removed": (
        "The reported content has been removed and the associated account "
        "suspended. Ticket {ticket} is now closed.",
        "Resolved — content removed ({ticket})",
    ),
    "more_info": (
        "We require additional information before we can act on ticket "
        "{ticket}. Please provide proof of trademark ownership and a "
        "statement of authority to act on behalf of the rights holder.",
        "Additional information required — {ticket}",
    ),
    "rejected": (
        "We have reviewed ticket {ticket} and determined that the reported "
        "content does not violate our acceptable-use policy. We will not be "
        "taking action. You may wish to contact the registrant directly.",
        "No action taken — {ticket}",
    ),
    "auto_reply": (
        "This is an automated response. Your message has been received. Do "
        "not reply to this address.",
        "Automatic reply: your message has been received",
    ),
    #: The point of this one is that it is genuinely unclassifiable. It must
    #: not be guessable into "removed" or "rejected".
    "vague": (
        "Thanks for getting in touch. We have passed this to the relevant "
        "team. Please note that our policies have recently changed and some "
        "requests may be handled differently going forward.",
        "Re: your enquiry",
    ),
}

PROVIDER_DESKS = [
    "abuse@registrar-example.com",
    "abuse@hosting-example.net",
    "trust-safety@platform-example.com",
    "legal@cdn-example.com",
]


@dataclass(slots=True)
class SentMessage:
    """One entry in the dev outbox."""

    mail: OutboundMail
    message_id: str
    sent_at: datetime
    #: Set once a synthetic reply has been produced, so polling does not
    #: generate an endless stream of answers to the same submission.
    replied: bool = False


@dataclass(slots=True)
class Outbox:
    """In-process outbox.

    Process-local, which is the right scope: it exists so a developer or a
    test can see what would have been sent. Durable correspondence lives in
    comms.Message, written by the service layer from the result of send().
    """

    messages: list[SentMessage] = field(default_factory=list)

    def add(self, mail: OutboundMail, message_id: str, sent_at: datetime) -> SentMessage:
        entry = SentMessage(mail=mail, message_id=message_id, sent_at=sent_at)
        self.messages.append(entry)
        return entry

    def find(self, message_id: str) -> SentMessage | None:
        return next((m for m in self.messages if m.message_id == message_id), None)

    def awaiting_reply(self, mailbox_address: str) -> list[SentMessage]:
        return [
            m
            for m in self.messages
            if not m.replied and m.mail.from_address.lower() == mailbox_address.lower()
        ]

    def clear(self) -> None:
        self.messages.clear()


#: Module-level so the outbox survives across adapter resolutions within a
#: process — the adapter itself is cached, but a test that clears the cache
#: should not lose the outbox it is asserting against.
outbox = Outbox()


class MockMailTransport(BaseMailTransport):
    """Records outbound mail and synthesises provider replies."""

    name = "mock-mail"
    synthetic = True

    #: How long a provider waits before replying, in the synthetic timeline.
    #: Zero means poll() answers immediately, which is what a demo needs.
    reply_delay = timedelta(seconds=0)

    def __init__(self) -> None:
        self.log = MockCallLog()
        self.outbox = outbox

    def health(self) -> AdapterHealth:
        return AdapterHealth(
            name=self.name,
            status="degraded",
            detail=(
                f"Synthetic transport — {len(self.outbox.messages)} message(s) "
                "in the development outbox; nothing has been delivered"
            ),
            detail_ar="ناقل اصطناعي — لم يتم إرسال أي رسالة فعلياً",
            last_success_at=timezone.now(),
            synthetic=True,
        )

    # ── Sending ───────────────────────────────────────────────────────────

    def send(self, mail: OutboundMail) -> SendResult:
        self.log.record("send", to=mail.to, subject=mail.subject)
        now = timezone.now()

        if not mail.to:
            return SendResult(
                accepted=False,
                error="no recipient",
                error_ar="لا يوجد مستلم",
                synthetic=True,
            )

        # Shaped like a real Message-ID so threading logic that parses one is
        # exercised rather than bypassed.
        token = f"{seed_for('msgid', mail.subject, mail.to, now.isoformat()):016x}"
        domain = mail.from_address.split("@")[-1] or "localhost"
        message_id = f"<{token}@{domain}>"

        self.outbox.add(mail, message_id, now)

        return SendResult(
            accepted=True,
            message_id=message_id,
            sent_at=now,
            sandbox=True,
            synthetic=True,
        )

    # ── Receiving ─────────────────────────────────────────────────────────

    def poll(
        self, mailbox_address: str, *, since: datetime | None = None
    ) -> tuple[InboundMail, ...]:
        """Synthesise a reply for each unanswered submission from this mailbox."""
        self.log.record("poll", mailbox=mailbox_address)
        now = timezone.now()
        replies: list[InboundMail] = []

        for sent in self.outbox.awaiting_reply(mailbox_address):
            if now - sent.sent_at < self.reply_delay:
                continue
            if since and sent.sent_at < since:
                continue

            reply = self._synthesise_reply(sent, now)
            sent.replied = True
            replies.append(reply)

        replies.sort(key=lambda r: r.received_at)
        return tuple(replies)

    def _synthesise_reply(self, sent: SentMessage, now: datetime) -> InboundMail:
        archetype = self._archetype(sent.message_id)
        rng = rng_for("reply", sent.message_id)
        ticket = f"AB-{seed_for('ticket', sent.message_id) % 900000 + 100000}"

        body_template, subject_template = REPLY_BODIES[archetype]
        desk = (
            sent.mail.to[0]
            if sent.mail.to
            else PROVIDER_DESKS[seed_for("desk", sent.message_id) % len(PROVIDER_DESKS)]
        )

        return InboundMail(
            message_id=f"<reply-{seed_for('reply-id', sent.message_id):016x}@provider.example>",
            from_address=desk,
            to=(sent.mail.from_address,),
            subject=subject_template.format(ticket=ticket),
            body=body_template.format(ticket=ticket),
            received_at=now - timedelta(minutes=rng.randint(0, 90)),
            # The threading headers a real reply would carry. These are what
            # the comms service matches on to attach the reply to its takedown.
            in_reply_to=sent.message_id,
            references=(sent.message_id,),
            is_auto_reply=archetype == "auto_reply",
            synthetic=True,
        )

    def _archetype(self, message_id: str) -> str:
        roll = (seed_for("reply-archetype", message_id) % 10_000) / 10_000
        cumulative = 0.0
        for name, weight in REPLY_ARCHETYPES:
            cumulative += weight
            if roll < cumulative:
                return name
        return REPLY_ARCHETYPES[-1][0]

    # ── Classification ────────────────────────────────────────────────────

    #: Phrase sets per intent. Keyword matching, openly — a real deployment
    #: may put a model behind this, and the interface is the same either way.
    _SIGNALS: dict[str, tuple[str, ...]] = {
        "removed": (
            "has been removed", "been suspended", "taken down", "now closed",
            "content removed", "account suspended", "disabled the",
        ),
        "rejected": (
            "does not violate", "will not be taking action", "no action",
            "declined", "unable to action", "outside the scope",
        ),
        "more_info": (
            "require additional", "please provide", "further information",
            "proof of", "statement of authority", "need more",
        ),
        "acknowledgement": (
            "thank you for your report", "has been logged", "will review",
            "received your report", "ticket", "reference number",
        ),
    }

    def classify(self, mail: InboundMail) -> IntentVerdict:
        self.log.record("classify", message_id=mail.message_id)
        text = f"{mail.subject}\n{mail.body}".lower()

        if mail.is_auto_reply or "automated response" in text or "do not reply" in text:
            return IntentVerdict(
                intent="auto_reply",
                confidence=0.95,
                reason="Message identifies itself as an automated response",
                reason_ar="الرسالة تُعرّف نفسها كرد آلي",
            )

        # Score each intent by how many of its phrases appear. Checked in a
        # fixed order of consequence: a reply that both acknowledges and
        # confirms removal is a removal.
        scores = {
            intent: sum(1 for phrase in phrases if phrase in text)
            for intent, phrases in self._SIGNALS.items()
        }
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        best_intent, best_score = ranked[0]
        runner_up = ranked[1][1] if len(ranked) > 1 else 0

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
                    f"({ranked[0][0]} and {ranked[1][0]}); a person should read it."
                ),
                reason_ar="يحتمل الرد أكثر من نتيجة؛ يحتاج إلى مراجعة بشرية.",
            )

        confidence = min(0.95, 0.55 + 0.15 * best_score)
        if best_intent == "removed":
            reason = "Reply states the content has been removed or suspended"
            reason_ar = "يفيد الرد بأن المحتوى قد أُزيل أو عُلّق"
        elif best_intent == "rejected":
            reason = "Reply declines to act on the request"
            reason_ar = "يرفض الرد اتخاذ إجراء بشأن الطلب"
        elif best_intent == "more_info":
            reason = "Reply asks for further information before acting"
            reason_ar = "يطلب الرد معلومات إضافية قبل اتخاذ إجراء"
        else:
            reason = "Reply acknowledges receipt without stating an outcome"
            reason_ar = "يؤكد الرد الاستلام دون بيان النتيجة"

        return IntentVerdict(
            intent=best_intent,
            confidence=round(confidence, 2),
            reason=reason,
            reason_ar=reason_ar,
        )

    def verify_domain(self, domain: str) -> dict[str, str]:
        """AC-M0-06 — SPF, DKIM and DMARC on the sending domain.

        Reported as passing for the mock, because a demo where the operator's
        own mail domain looks misconfigured would be read as a real problem.
        The ``synthetic`` marker is what keeps that honest.
        """
        self.log.record("verify_domain", domain=domain)
        return {
            "spf": "pass",
            "dkim": "pass",
            "dmarc": "quarantine",
            "synthetic": "true",
        }


class UnavailableMailTransport(BaseMailTransport):
    """Always fails to send. Exercises the deferred-not-dropped path.

    FR-QTA-05 and FR-SCH-06 share a rule that applies here too: work is never
    discarded silently. A takedown that could not be sent must stay queued and
    visible, not vanish.
    """

    name = "unavailable-mail"
    synthetic = True

    def health(self) -> AdapterHealth:
        return AdapterHealth(
            name=self.name,
            status="unavailable",
            detail="Mail transport unreachable",
            detail_ar="ناقل البريد غير متاح",
            last_error="configured as unavailable",
            last_error_at=timezone.now(),
            synthetic=True,
        )

    def send(self, mail: OutboundMail) -> SendResult:
        return SendResult(
            accepted=False,
            error="mail transport unreachable",
            error_ar="ناقل البريد غير متاح",
            synthetic=True,
        )

    def classify(self, mail: InboundMail) -> IntentVerdict:
        return IntentVerdict(intent="ambiguous", confidence=0.0, reason="transport unavailable")
