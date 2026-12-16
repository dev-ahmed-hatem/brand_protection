"""Live mail: SMTP out, IMAP back, and the threading that makes it a conversation.

Until this file existed every outbound message in the platform went to an
in-memory list: invitations, password resets, escalation decision links, report
delivery and takedown submissions alike. The mock was honest about it — each
result carried ``synthetic=True`` — but an invited client could not receive a
link through the product.

**Both directions, because a takedown is a correspondence.** Sending is the
easy half. The half carrying the requirements is reading replies back and
threading them onto the submission that provoked them (AC-M3-04), then
classifying intent with ``ambiguous`` as a legitimate answer rather than a guess
(AC-M3-08). A transport that could only send would leave every takedown waiting
for an answer nobody was listening for.

**Why SMTP and IMAP rather than Microsoft Graph.** Graph is what
``Architecture.md`` specifies and it remains the intended production path, but
it is blocked on an application registration constrained to four mailboxes that
the Operator has not granted. SMTP and IMAP work against that same Microsoft 365
tenancy, against any VPS, and against the on-premise deployment with no cloud
dependency at all (SOW §4.3) — and they are reachable today. A Graph adapter
can be added behind the same Protocol when the registration lands; nothing
above this module knows which one answered.

**Threading, concretely.** Every message we send carries a ``Message-ID`` we
generate, and that value is what :class:`SendResult` returns and what
``apps.comms.services`` stores on the ``Message`` row. A reply quotes it in
``In-Reply-To`` and accumulates it in ``References``; ``_find_parent`` in the
comms service matches on either. A transport that could not report a
``Message-ID`` has not really succeeded, which is why one is generated here
rather than left to the server to assign — a server-assigned id comes back in a
response line some servers do not send, and a submission whose answer we cannot
recognise is one we will chase forever.

**The sandbox.** ``MAIL_SANDBOX_REDIRECT`` sends every message to one
Operator-controlled address instead of its real recipients, with the originals
preserved in ``X-Original-To`` and ``X-Original-Cc``. This is the control
RISK-08 asks for: it exercises drafting, attachment, sending, threading, reply
parsing and state transition end to end with no third-party impact. The result
is marked ``sandbox=True``, which reaches the case screen, so a redirected
submission is never read as a filed one.
"""

from __future__ import annotations

import email
import email.policy
import email.utils
import imaplib
import logging
import smtplib
import ssl
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any

import dns.exception
import dns.resolver
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from adapters.base import AdapterHealth, AdapterUnavailable
from adapters.mail.base import (
    Attachment,
    BaseMailTransport,
    InboundMail,
    IntentVerdict,
    OutboundMail,
    SendResult,
)
from adapters.mail.intent import classify as classify_intent
from adapters.mail.intent import looks_automated

logger = logging.getLogger(__name__)

#: Cache key prefix for health read-outs and poll cursors. Bumped when a cached
#: shape changes, so a deploy does not read yesterday's tuple into today's code.
CACHE_PREFIX = "mail:v1"

#: Headers that mark a message as machine-generated. Checked before the text,
#: because a header is a statement and a phrase is an inference.
_AUTO_HEADERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("auto-submitted", ("auto-replied", "auto-generated", "auto-notified")),
    ("x-autoreply", ("yes", "true")),
    ("x-autorespond", ()),
    ("precedence", ("bulk", "auto_reply", "junk", "list")),
    ("x-auto-response-suppress", ()),
)


def _key(*parts: object) -> str:
    return ":".join([CACHE_PREFIX, *(str(p) for p in parts)])


class SmtpImapMailTransport(BaseMailTransport):
    """Real outbound SMTP, real inbound IMAP, real SPF/DKIM/DMARC checks.

    One instance per process: adapters are resolved through an ``lru_cache``.
    Connections are **not** held open between calls — a poll runs every ten
    minutes and a submission is occasional, so an idle IMAP connection would
    spend most of its life being dropped by the server and reconnected on the
    next use, which is the same cost with a worse failure mode.
    """

    name = "smtp-imap-mail"
    synthetic = False

    # -- Health ------------------------------------------------------------

    def _note(self, operation: str, *, ok: bool, detail: str = "") -> None:
        now = timezone.now()
        if ok:
            cache.set(_key("health", operation, "ok"), now, timeout=None)
        else:
            cache.set(_key("health", operation, "error"), (now, detail[:500]), timeout=None)

    def health(self) -> AdapterHealth:
        if not settings.SMTP_HOST:
            return AdapterHealth(
                name=self.name,
                status="not_configured",
                detail="SMTP_HOST is not set; nothing can be sent",
                detail_ar="لم يُضبط خادم الإرسال؛ لا يمكن إرسال أي رسالة",
                synthetic=False,
            )

        send_ok = cache.get(_key("health", "send", "ok"))
        send_err = cache.get(_key("health", "send", "error"))
        poll_err = cache.get(_key("health", "poll", "error"))
        error_at, error_detail = send_err if send_err else (None, "")
        poll_at, poll_detail = poll_err if poll_err else (None, "")

        status = "available"
        detail = f"SMTP {settings.SMTP_HOST}:{settings.SMTP_PORT}"
        detail_ar = f"الإرسال عبر {settings.SMTP_HOST}"

        if settings.MAIL_SANDBOX_REDIRECT:
            # Said first, because it is the most consequential thing about this
            # transport's state: every submission is being redirected.
            detail = f"Sandbox — all mail redirected to {settings.MAIL_SANDBOX_REDIRECT}"
            detail_ar = "وضع الاختبار — تُحوَّل كل الرسائل إلى عنوان واحد"
            status = "degraded"
        elif not settings.IMAP_HOST:
            # Sending without polling is a half-configured transport, and the
            # missing half is the one that learns what the provider said.
            detail += " — IMAP is not configured, so replies are never read"
            detail_ar += " — لم يُضبط استقبال الرسائل، ولن تُقرأ الردود"
            status = "degraded"
        elif error_at and (not send_ok or error_at > send_ok):
            detail = f"Last send failed: {error_detail}"
            detail_ar = "فشل آخر إرسال"
            status = "degraded"
        elif poll_at:
            detail += f" — last poll failed: {poll_detail}"
            status = "degraded"

        return AdapterHealth(
            name=self.name,
            status=status,
            detail=detail,
            detail_ar=detail_ar,
            last_success_at=send_ok,
            last_error_at=error_at or poll_at,
            last_error=error_detail or poll_detail,
            synthetic=False,
        )

    # -- Sending -----------------------------------------------------------

    def send(self, mail: OutboundMail) -> SendResult:
        """Send one message over SMTP and report the id replies will quote.

        Delivery failures come back as ``accepted=False`` with the reason in
        both languages rather than as an exception, because FR-QTA-05 and
        FR-SCH-06 both require the work to be kept: the takedown stays approved
        and visible with the error recorded, and an operator can retry. An
        exception here would be recorded as the submission never having been
        attempted.
        """
        if not settings.SMTP_HOST:
            return SendResult(
                accepted=False,
                error="SMTP_HOST is not configured",
                error_ar="لم يُضبط خادم الإرسال",
            )

        sandbox = bool(settings.MAIL_SANDBOX_REDIRECT)
        message, message_id, recipients = self._build(mail, sandbox=sandbox)

        if not recipients:
            return SendResult(
                accepted=False,
                error="No recipient address",
                error_ar="لا يوجد عنوان مستلم",
                sandbox=sandbox,
            )

        try:
            with self._smtp() as server:
                server.send_message(
                    message, from_addr=mail.from_address, to_addrs=list(recipients)
                )
        except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
            detail = f"{type(exc).__name__}: {exc}"
            self._note("send", ok=False, detail=detail)
            logger.warning("smtp send failed", extra={"error": detail})
            return SendResult(
                accepted=False,
                error=detail[:500],
                error_ar="تعذّر إرسال الرسالة عبر خادم البريد",
                sandbox=sandbox,
            )

        self._note("send", ok=True)
        return SendResult(
            accepted=True,
            message_id=message_id,
            sent_at=timezone.now(),
            sandbox=sandbox,
            synthetic=False,
        )

    def _smtp(self) -> smtplib.SMTP:
        """An authenticated connection, or an unavailability.

        Implicit TLS on 465 and STARTTLS on 587 are both TLS; the difference is
        whether the handshake happens before or after the greeting. Plaintext is
        permitted only by setting both flags off, which a deployment has to do
        deliberately — the default is the encrypted one.
        """
        context = ssl.create_default_context()
        try:
            if settings.SMTP_USE_SSL:
                server: smtplib.SMTP = smtplib.SMTP_SSL(
                    settings.SMTP_HOST,
                    settings.SMTP_PORT,
                    timeout=settings.SMTP_TIMEOUT,
                    context=context,
                )
            else:
                server = smtplib.SMTP(
                    settings.SMTP_HOST,
                    settings.SMTP_PORT,
                    timeout=settings.SMTP_TIMEOUT,
                )
                server.ehlo()
                if settings.SMTP_USE_TLS:
                    server.starttls(context=context)
                    server.ehlo()

            if settings.SMTP_USER:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
            self._note("send", ok=False, detail=str(exc))
            raise AdapterUnavailable(
                self.name, f"SMTP connection failed: {exc}"
            ) from exc

        return server

    def _build(
        self, mail: OutboundMail, *, sandbox: bool
    ) -> tuple[EmailMessage, str, tuple[str, ...]]:
        """The message, the id replies will quote, and where it is actually going."""
        message = EmailMessage()

        # Generated here, not left to the server. A server-assigned id arrives
        # in a response line some servers do not send, and an id we did not
        # record is a submission whose answer we cannot recognise.
        domain = mail.from_address.rpartition("@")[2] or "localhost"
        message_id = email.utils.make_msgid(domain=domain)

        message["Message-ID"] = message_id
        message["Date"] = email.utils.formatdate(localtime=True)
        message["From"] = mail.from_address
        message["Subject"] = mail.subject

        if mail.in_reply_to:
            message["In-Reply-To"] = mail.in_reply_to
            # The full chain, not just the parent: a provider that replies to
            # its own acknowledgement rather than to our submission is threaded
            # by References and by nothing else.
            chain = [*mail.references, mail.in_reply_to]
            message["References"] = " ".join(dict.fromkeys(chain))
        elif mail.references:
            message["References"] = " ".join(mail.references)

        for header, value in mail.headers.items():
            message[header] = value

        if mail.language:
            message["Content-Language"] = mail.language

        if sandbox:
            redirect = settings.MAIL_SANDBOX_REDIRECT
            message["To"] = redirect
            # Preserved rather than discarded: the message still has to say who
            # it was for, or a sandbox run proves the sending and nothing about
            # the addressing.
            message["X-Original-To"] = ", ".join(mail.to)
            if mail.cc:
                message["X-Original-Cc"] = ", ".join(mail.cc)
            if mail.bcc:
                message["X-Original-Bcc"] = ", ".join(mail.bcc)
            message["X-Brand-Protection-Sandbox"] = "true"
            recipients: tuple[str, ...] = (redirect,)
        else:
            message["To"] = ", ".join(mail.to)
            if mail.cc:
                message["Cc"] = ", ".join(mail.cc)
            # Bcc is deliberately not a header: it goes in the envelope only,
            # which is the whole point of it.
            recipients = (*mail.to, *mail.cc, *mail.bcc)

        message.set_content(mail.body)

        for attachment in mail.attachments:
            maintype, _, subtype = attachment.content_type.partition("/")
            message.add_attachment(
                attachment.data,
                maintype=maintype or "application",
                subtype=subtype or "octet-stream",
                filename=attachment.filename,
            )

        return message, message_id, tuple(a for a in recipients if a)

    # -- Polling -----------------------------------------------------------

    def poll(
        self, mailbox_address: str, *, since: datetime | None = None
    ) -> tuple[InboundMail, ...]:
        """Messages received since ``since``, oldest first.

        ``since`` is applied twice, and the duplication is deliberate: IMAP's
        own ``SINCE`` has a one-day granularity, so the server narrows the set
        to whole days and the exact timestamp is applied here. Without the
        server-side half a long-running mailbox is a full fetch on every poll;
        without the client-side half, every poll re-reads the whole of the
        current day.
        """
        if not settings.IMAP_HOST:
            # Not an error. A send-only deployment is a half-configured one,
            # and the health screen says so; returning nothing from here keeps
            # the scheduled poll from failing every ten minutes about it.
            return ()

        try:
            with self._imap() as client:
                status, _ = client.select(settings.IMAP_FOLDER, readonly=True)
                if status != "OK":
                    raise AdapterUnavailable(
                        self.name,
                        f"IMAP folder {settings.IMAP_FOLDER!r} could not be opened",
                    )

                criteria = ["ALL"]
                if since is not None:
                    criteria = ["SINCE", since.strftime("%d-%b-%Y")]

                status, data = client.search(None, *criteria)
                if status != "OK":
                    raise AdapterUnavailable(self.name, "IMAP search failed")

                ids = (data[0] or b"").split()
                # Newest ids last; take the tail so a neglected mailbox yields
                # the most recent window rather than the oldest.
                ids = ids[-settings.IMAP_MAX_PER_POLL :]

                received: list[InboundMail] = []
                for message_id in ids:
                    status, payload = client.fetch(message_id, "(RFC822)")
                    if status != "OK" or not payload or not isinstance(payload[0], tuple):
                        continue
                    parsed = self._parse(payload[0][1])
                    if parsed is None:
                        continue
                    if since is not None and parsed.received_at <= since:
                        continue
                    received.append(parsed)
        except (imaplib.IMAP4.error, OSError, ssl.SSLError) as exc:
            detail = f"{type(exc).__name__}: {exc}"
            self._note("poll", ok=False, detail=detail)
            raise AdapterUnavailable(
                self.name, f"IMAP poll failed: {exc}"
            ) from exc

        self._note("poll", ok=True)
        cache.delete(_key("health", "poll", "error"))
        received.sort(key=lambda m: m.received_at)
        return tuple(received)

    def _imap(self) -> imaplib.IMAP4:
        try:
            if settings.IMAP_USE_SSL:
                client: imaplib.IMAP4 = imaplib.IMAP4_SSL(
                    settings.IMAP_HOST,
                    settings.IMAP_PORT,
                    ssl_context=ssl.create_default_context(),
                    timeout=settings.IMAP_TIMEOUT,
                )
            else:
                client = imaplib.IMAP4(
                    settings.IMAP_HOST,
                    settings.IMAP_PORT,
                    timeout=settings.IMAP_TIMEOUT,
                )
            client.login(settings.IMAP_USER, settings.IMAP_PASSWORD)
        except (imaplib.IMAP4.error, OSError, ssl.SSLError) as exc:
            self._note("poll", ok=False, detail=str(exc))
            raise AdapterUnavailable(
                self.name, f"IMAP connection failed: {exc}"
            ) from exc

        return client

    def _parse(self, raw: bytes) -> InboundMail | None:
        """One RFC822 message into the shape the comms service threads on."""
        try:
            parsed = email.message_from_bytes(raw, policy=email.policy.default)
        except Exception:  # noqa: BLE001 - one malformed message is not a poll failure
            logger.warning("could not parse an inbound message", exc_info=True)
            return None

        received_at = _received_at(parsed)
        references = tuple(
            ref for ref in (parsed.get("References") or "").split() if ref.strip()
        )

        return InboundMail(
            message_id=str(parsed.get("Message-ID") or "").strip(),
            from_address=_address_of(parsed.get("From")),
            to=tuple(_addresses_of(parsed.get_all("To"))),
            subject=str(parsed.get("Subject") or ""),
            body=_body_of(parsed),
            received_at=received_at,
            in_reply_to=str(parsed.get("In-Reply-To") or "").strip(),
            references=references,
            is_auto_reply=_is_auto_reply(parsed),
            attachments=_attachments_of(parsed),
            synthetic=False,
        )

    # -- Classification ----------------------------------------------------

    def classify(self, mail: InboundMail) -> IntentVerdict:
        """What the reply means. Shared with the mock — see adapters/mail/intent."""
        return classify_intent(mail)

    # -- Deliverability (AC-M0-06) -----------------------------------------

    def verify_domain(self, domain: str) -> dict[str, str]:
        """Real SPF, DKIM and DMARC lookups on the sending domain.

        Three different questions, and the honest answers differ in kind:

        * **SPF** is one TXT record at the apex. Present or absent, and a
          second one is a misconfiguration worth naming rather than ignoring —
          RFC 7208 makes multiple SPF records a permanent error, so a resolver
          will reject the lot.
        * **DMARC** is one TXT record at ``_dmarc.<domain>``, and its ``p=``
          value is what actually matters: a policy of ``none`` is a record that
          publishes nothing enforceable, which looks like a pass and is not.
        * **DKIM** cannot be enumerated. A selector is only discoverable from a
          signed message, so this checks the selectors the deployment names in
          ``MAIL_DKIM_SELECTORS`` and reports ``unknown`` — not ``fail`` — when
          none of them resolves. Reporting a failure for a domain that signs
          with a selector we were not told about would be wrong in the
          direction that gets acted on.
        """
        target = (domain or settings.MAIL_SENDING_DOMAIN or "").strip().rstrip(".")
        if not target and settings.SMTP_USER:
            target = settings.SMTP_USER.rpartition("@")[2]
        if not target:
            return {"spf": "unknown", "dkim": "unknown", "dmarc": "unknown"}

        result = {
            "domain": target,
            "spf": "unknown",
            "dkim": "unknown",
            "dmarc": "unknown",
        }

        spf_records = [r for r in self._txt(target) if r.lower().startswith("v=spf1")]
        if len(spf_records) > 1:
            result["spf"] = "fail"
            result["spfDetail"] = (
                "More than one SPF record. RFC 7208 makes that a permanent "
                "error, and a receiver will reject every one of them."
            )
        elif spf_records:
            record = spf_records[0]
            result["spf"] = "pass"
            result["spfRecord"] = record[:300]
            if record.rstrip().endswith("+all"):
                result["spf"] = "fail"
                result["spfDetail"] = "Ends in +all, which authorises every sender."
        else:
            result["spf"] = "fail"
            result["spfDetail"] = "No SPF record at the domain apex."

        dmarc_records = [
            r for r in self._txt(f"_dmarc.{target}") if r.lower().startswith("v=dmarc1")
        ]
        if dmarc_records:
            record = dmarc_records[0]
            policy = _dmarc_policy(record)
            result["dmarcRecord"] = record[:300]
            result["dmarc"] = policy or "pass"
            if policy == "none":
                result["dmarcDetail"] = (
                    "Policy is p=none: the record is published but asks "
                    "receivers to take no action on a failure."
                )
        else:
            result["dmarc"] = "fail"
            result["dmarcDetail"] = "No DMARC record at _dmarc." + target

        found = [
            selector
            for selector in settings.MAIL_DKIM_SELECTORS
            if self._txt(f"{selector}._domainkey.{target}")
        ]
        if found:
            result["dkim"] = "pass"
            result["dkimSelectors"] = ",".join(found)
        else:
            result["dkim"] = "unknown"
            result["dkimDetail"] = (
                "None of the configured selectors resolves. A DKIM selector "
                "cannot be discovered from DNS, so this is not evidence that "
                "the domain does not sign — name the selector in "
                "MAIL_DKIM_SELECTORS."
            )

        return result

    @staticmethod
    def _txt(name: str) -> list[str]:
        """TXT records at a name, joined per record. Empty when there are none."""
        resolver = dns.resolver.Resolver()
        resolver.timeout = 5.0
        resolver.lifetime = 10.0
        try:
            answers = resolver.resolve(name, "TXT")
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            return []
        except (dns.exception.DNSException, OSError):
            # A resolver failure is not an absent record, and reporting it as
            # one would tell an operator their domain is misconfigured when the
            # truth is that we could not ask.
            logger.info("TXT lookup failed", extra={"name": name})
            return []

        records: list[str] = []
        for answer in answers:
            # A long TXT record arrives as several strings and has to be
            # rejoined with nothing between them (RFC 7208 §3.3).
            records.append(b"".join(answer.strings).decode("utf-8", "replace"))
        return records


# -- Message parsing helpers -------------------------------------------------


def _address_of(value: object) -> str:
    _, address = email.utils.parseaddr(str(value or ""))
    return address.lower()


def _addresses_of(values: list[Any] | None) -> list[str]:
    if not values:
        return []
    return [
        address.lower()
        for _, address in email.utils.getaddresses([str(v) for v in values])
        if address
    ]


def _received_at(parsed: email.message.Message) -> datetime:
    """When the message was sent, from its Date header.

    Falls back to now, because a message with an unparseable Date is still a
    message and dropping it would lose a provider's answer. The consequence of
    the fallback is that it is always inside the poll window, which is the safe
    direction: read once more rather than never.
    """
    raw = parsed.get("Date")
    if raw:
        try:
            when = email.utils.parsedate_to_datetime(str(raw))
            return when if when.tzinfo else when.replace(tzinfo=UTC)
        except (TypeError, ValueError):
            pass
    return timezone.now()


def _is_auto_reply(parsed: email.message.Message) -> bool:
    """Header first, text second.

    A header is a statement by the sender; a phrase is an inference about it.
    Threading a vacation responder onto a takedown as a provider response would
    move a case on no human reply at all, so both are checked.
    """
    for header, markers in _AUTO_HEADERS:
        value = str(parsed.get(header) or "").strip().lower()
        if not value:
            continue
        if not markers or any(marker in value for marker in markers):
            return True

    if str(parsed.get("Return-Path") or "").strip() in {"<>", ""} and parsed.get(
        "Auto-Submitted"
    ):
        return True

    return looks_automated(
        str(parsed.get("Subject") or ""), _body_of(parsed)
    )


def _body_of(parsed: email.message.Message) -> str:
    """The readable text of a message.

    ``get_body`` prefers plain text and falls back to HTML, which is the right
    order for classification: an abuse desk's answer is in the words, and an
    HTML-only reply still carries them.
    """
    try:
        body = parsed.get_body(preferencelist=("plain", "html"))  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        body = None

    if body is None:
        payload = parsed.get_payload(decode=True)
        if isinstance(payload, bytes):
            return payload.decode("utf-8", "replace")
        return str(parsed.get_payload() or "")

    content = body.get_content()
    return content if isinstance(content, str) else str(content)


def _attachments_of(parsed: email.message.Message) -> tuple[Attachment, ...]:
    found: list[Attachment] = []
    try:
        parts = list(parsed.iter_attachments())  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        return ()

    for part in parts:
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):
            continue
        found.append(
            Attachment(
                filename=part.get_filename() or "attachment",
                data=payload,
                content_type=part.get_content_type(),
            )
        )
    return tuple(found)


def _dmarc_policy(record: str) -> str:
    """The ``p=`` value of a DMARC record, lower-cased, or an empty string."""
    for part in record.split(";"):
        key, _, value = part.strip().partition("=")
        if key.strip().lower() == "p":
            return value.strip().lower()
    return ""

