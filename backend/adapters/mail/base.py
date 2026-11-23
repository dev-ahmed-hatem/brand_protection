"""Mail transport interface (FR-COM-01, ADR-009).

Microsoft Graph in the cloud, SMTP+IMAP on premise, behind one interface — so
the on-premise deployment carries no mandatory outbound dependency on the
operator's cloud (SOW), and neither path is a special case in the calling code.

The interface covers both directions because takedown correspondence is a
conversation. Sending is the easy half; the half that carries the requirements
is reading replies back and threading them to the submission that provoked
them (AC-M3-04), then classifying intent with ``ambiguous`` as a legitimate
answer rather than a guess (AC-M3-08).

Classification lives here rather than in the comms service for one reason: a
real Graph implementation can use the provider's own conversation threading
and headers, while an IMAP one has to fall back on ``In-Reply-To`` and
``References``. The caller should not have to know which.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol, runtime_checkable

from adapters.base import Adapter, AdapterHealth


@dataclass(frozen=True, slots=True)
class Attachment:
    filename: str
    data: bytes
    content_type: str = "application/octet-stream"

    @property
    def size(self) -> int:
        return len(self.data)


@dataclass(frozen=True, slots=True)
class OutboundMail:
    """One message to send."""

    from_address: str
    to: tuple[str, ...]
    subject: str
    body: str
    cc: tuple[str, ...] = ()
    bcc: tuple[str, ...] = ()
    #: Set to thread a follow-up onto an existing conversation.
    in_reply_to: str = ""
    references: tuple[str, ...] = ()
    attachments: tuple[Attachment, ...] = ()
    headers: dict[str, str] = field(default_factory=dict)
    language: str = "en"


@dataclass(frozen=True, slots=True)
class SendResult:
    """What came back from the transport.

    ``message_id`` is the value every later reply will be threaded against,
    so a transport that cannot report one has not really succeeded — a
    submission we cannot recognise the answer to is a submission we will chase
    forever.
    """

    accepted: bool
    message_id: str = ""
    sent_at: datetime | None = None
    error: str = ""
    error_ar: str = ""
    sandbox: bool = False
    synthetic: bool = False


@dataclass(frozen=True, slots=True)
class InboundMail:
    """One received message."""

    message_id: str
    from_address: str
    to: tuple[str, ...]
    subject: str
    body: str
    received_at: datetime
    in_reply_to: str = ""
    references: tuple[str, ...] = ()
    #: True for a vacation responder or a delivery notification. Separated
    #: because threading one of these onto a takedown as a provider response
    #: would move a case on no human reply at all.
    is_auto_reply: bool = False
    attachments: tuple[Attachment, ...] = ()
    synthetic: bool = False


@dataclass(frozen=True, slots=True)
class IntentVerdict:
    """A classification of an inbound reply.

    ``ambiguous`` is a first-class outcome. AC-M3-08 requires an ambiguous
    reply to be routed to human review *instead of being guessed*, so a
    transport that is unsure must say so rather than picking the most likely
    label.
    """

    intent: str
    confidence: float
    reason: str = ""
    reason_ar: str = ""

    @property
    def needs_human(self) -> bool:
        return self.intent == "ambiguous" or self.confidence < 0.6


@runtime_checkable
class MailTransport(Protocol):
    name: str
    synthetic: bool

    def health(self) -> AdapterHealth: ...

    def send(self, mail: OutboundMail) -> SendResult: ...

    def poll(
        self, mailbox_address: str, *, since: datetime | None = None
    ) -> tuple[InboundMail, ...]:
        """Messages received since ``since``. Ordered oldest first."""
        ...

    def classify(self, mail: InboundMail) -> IntentVerdict: ...

    def verify_domain(self, domain: str) -> dict[str, str]:
        """SPF, DKIM and DMARC state for a sending domain (AC-M0-06)."""
        ...


class BaseMailTransport(Adapter):
    name = "mail"

    def send(self, mail: OutboundMail) -> SendResult:
        raise NotImplementedError(f"{self.name} does not implement sending")

    def poll(
        self, mailbox_address: str, *, since: datetime | None = None
    ) -> tuple[InboundMail, ...]:
        return ()

    def classify(self, mail: InboundMail) -> IntentVerdict:
        raise NotImplementedError(f"{self.name} does not implement classification")

    def verify_domain(self, domain: str) -> dict[str, str]:
        return {"spf": "unknown", "dkim": "unknown", "dmarc": "unknown"}
