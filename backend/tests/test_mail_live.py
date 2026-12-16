"""The live mail transport: SMTP out, IMAP back, and the threading between them.

Nothing here opens a socket. The two connection factories — ``_smtp`` and
``_imap`` — are the single points where this adapter reaches the network, and
they are replaced with recording fakes, the same way ``test_feeds_live``
replaces ``_answers``. DNS for the deliverability checks is stubbed at ``_txt``.

What these tests are really about is the half that carries the requirements.
Sending is nearly trivial; the behaviour worth pinning down is that a reply can
be *recognised* as the answer to a particular submission (AC-M3-04), that a
vacation responder is not mistaken for a provider's decision, and that a reply
nobody can act on is reported as ambiguous rather than guessed (AC-M3-08).
"""

from __future__ import annotations

import email.utils
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

import pytest
from django.core.cache import cache

from adapters.base import AdapterUnavailable
from adapters.mail.base import Attachment, InboundMail, MailTransport, OutboundMail
from adapters.mail.live import SmtpImapMailTransport


@pytest.fixture(autouse=True)
def _clean_cache():
    """Health read-outs are process-wide and leak between tests."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def _configured(settings):
    settings.SMTP_HOST = "smtp.example"
    settings.SMTP_PORT = 587
    settings.SMTP_USER = "takedowns@operator.example"
    settings.SMTP_PASSWORD = "secret"
    settings.SMTP_USE_TLS = True
    settings.SMTP_USE_SSL = False
    settings.IMAP_HOST = "imap.example"
    settings.IMAP_USER = "takedowns@operator.example"
    settings.IMAP_PASSWORD = "secret"
    settings.IMAP_FOLDER = "INBOX"
    settings.IMAP_MAX_PER_POLL = 100
    settings.MAIL_SANDBOX_REDIRECT = ""
    settings.MAIL_SENDING_DOMAIN = "operator.example"
    settings.MAIL_DKIM_SELECTORS = ["default", "selector1"]


class FakeSmtp:
    """Records what was handed to ``send_message`` and nothing else."""

    def __init__(self, *, fail: Exception | None = None) -> None:
        self.sent: list[tuple[EmailMessage, str, list[str]]] = []
        self.fail = fail
        self.quit_called = False

    def send_message(self, message, from_addr, to_addrs):  # type: ignore[no-untyped-def]
        if self.fail is not None:
            raise self.fail
        self.sent.append((message, from_addr, list(to_addrs)))

    # The adapter uses the connection as a context manager, which is what
    # smtplib.SMTP supports.
    def __enter__(self):
        return self

    def __exit__(self, *exc):  # type: ignore[no-untyped-def]
        self.quit_called = True
        return False


class FakeImap:
    """An IMAP server holding a fixed set of raw messages."""

    def __init__(self, messages: dict[bytes, bytes], *, select_ok: bool = True) -> None:
        self.messages = messages
        self.select_ok = select_ok
        self.searched: list[tuple] = []
        self.selected: list[tuple[str, bool]] = []

    def select(self, folder, readonly=False):  # type: ignore[no-untyped-def]
        self.selected.append((folder, readonly))
        return ("OK" if self.select_ok else "NO"), [b""]

    def search(self, charset, *criteria):  # type: ignore[no-untyped-def]
        self.searched.append(criteria)
        return "OK", [b" ".join(self.messages)]

    def fetch(self, message_id, parts):  # type: ignore[no-untyped-def]
        raw = self.messages.get(message_id)
        if raw is None:
            return "NO", []
        return "OK", [(b"1 (RFC822 {%d}" % len(raw), raw)]

    def __enter__(self):
        return self

    def __exit__(self, *exc):  # type: ignore[no-untyped-def]
        return False


def with_smtp(transport: SmtpImapMailTransport, server: FakeSmtp) -> FakeSmtp:
    transport._smtp = lambda: server  # type: ignore[method-assign]
    return server


def with_imap(transport: SmtpImapMailTransport, server: FakeImap) -> FakeImap:
    transport._imap = lambda: server  # type: ignore[method-assign]
    return server


def raw_message(
    *,
    subject: str = "Re: abuse report",
    body: str = "The reported content has been removed.",
    message_id: str = "<provider-1@registrar.example>",
    in_reply_to: str = "",
    references: str = "",
    sender: str = "abuse@registrar.example",
    date: datetime | None = None,
    extra_headers: dict[str, str] | None = None,
) -> bytes:
    message = EmailMessage()
    message["Message-ID"] = message_id
    message["From"] = sender
    message["To"] = "takedowns@operator.example"
    message["Subject"] = subject
    message["Date"] = email.utils.format_datetime(
        date or datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
    )
    if in_reply_to:
        message["In-Reply-To"] = in_reply_to
    if references:
        message["References"] = references
    for header, value in (extra_headers or {}).items():
        message[header] = value
    message.set_content(body)
    return message.as_bytes()


def outbound(**overrides) -> OutboundMail:  # type: ignore[no-untyped-def]
    defaults = {
        "from_address": "takedowns@operator.example",
        "to": ("abuse@registrar.example",),
        "subject": "Abuse report: phishing at alnoor-login.com",
        "body": "Please remove the content at https://alnoor-login.com/.",
    }
    defaults.update(overrides)
    return OutboundMail(**defaults)  # type: ignore[arg-type]


# -- The contract ------------------------------------------------------------


def test_the_live_transport_satisfies_the_mail_protocol():
    assert isinstance(SmtpImapMailTransport(), MailTransport)


# -- Sending -----------------------------------------------------------------


def test_a_sent_message_reports_the_id_every_reply_will_quote():
    """A transport that cannot report a Message-ID has not really succeeded.

    The id is generated here rather than left to the server: a server-assigned
    id arrives in a response line some servers do not send, and a submission
    whose answer we cannot recognise is one we will chase forever.
    """
    transport = SmtpImapMailTransport()
    server = with_smtp(transport, FakeSmtp())

    result = transport.send(outbound())

    assert result.accepted is True
    assert result.message_id
    assert result.message_id.startswith("<") and result.message_id.endswith(">")
    assert "operator.example" in result.message_id
    assert result.sent_at is not None
    assert result.synthetic is False
    assert result.sandbox is False

    message, from_addr, to_addrs = server.sent[0]
    assert message["Message-ID"] == result.message_id
    assert from_addr == "takedowns@operator.example"
    assert to_addrs == ["abuse@registrar.example"]


def test_a_follow_up_carries_the_whole_reference_chain():
    """A provider that replies to its own acknowledgement rather than to our
    submission is threaded by References and by nothing else."""
    transport = SmtpImapMailTransport()
    server = with_smtp(transport, FakeSmtp())

    transport.send(
        outbound(
            in_reply_to="<provider-ack@registrar.example>",
            references=("<our-submission@operator.example>",),
        )
    )

    message, _, _ = server.sent[0]
    assert message["In-Reply-To"] == "<provider-ack@registrar.example>"
    assert message["References"].split() == [
        "<our-submission@operator.example>",
        "<provider-ack@registrar.example>",
    ]


def test_cc_is_a_header_and_bcc_is_only_an_envelope():
    transport = SmtpImapMailTransport()
    server = with_smtp(transport, FakeSmtp())

    transport.send(
        outbound(
            to=("abuse@registrar.example",),
            cc=("legal@client.example",),
            bcc=("archive@operator.example",),
        )
    )

    message, _, to_addrs = server.sent[0]
    assert message["Cc"] == "legal@client.example"
    # The whole point of a blind copy.
    assert message["Bcc"] is None
    assert to_addrs == [
        "abuse@registrar.example",
        "legal@client.example",
        "archive@operator.example",
    ]


def test_attachments_keep_their_filename_and_type():
    transport = SmtpImapMailTransport()
    server = with_smtp(transport, FakeSmtp())

    transport.send(
        outbound(
            attachments=(
                Attachment(
                    filename="evidence-pack.pdf",
                    data=b"%PDF-1.7 fake",
                    content_type="application/pdf",
                ),
            )
        )
    )

    message, _, _ = server.sent[0]
    attached = list(message.iter_attachments())
    assert len(attached) == 1
    assert attached[0].get_filename() == "evidence-pack.pdf"
    assert attached[0].get_content_type() == "application/pdf"
    assert attached[0].get_payload(decode=True) == b"%PDF-1.7 fake"


def test_a_delivery_failure_is_reported_rather_than_raised():
    """FR-QTA-05 / FR-SCH-06: the work is kept.

    The takedown stays approved and visible with the error recorded, and an
    operator can retry. An exception here would be recorded as the submission
    never having been attempted.
    """
    import smtplib

    transport = SmtpImapMailTransport()
    with_smtp(transport, FakeSmtp(fail=smtplib.SMTPRecipientsRefused({})))

    result = transport.send(outbound())

    assert result.accepted is False
    assert result.message_id == ""
    assert "SMTPRecipientsRefused" in result.error
    assert result.error_ar  # a refusal a client may read has to be in both
    assert transport.health().status == "degraded"


def test_an_unconfigured_transport_refuses_without_pretending(settings):
    settings.SMTP_HOST = ""

    result = SmtpImapMailTransport().send(outbound())

    assert result.accepted is False
    assert "not configured" in result.error


def test_a_message_with_no_recipient_is_refused():
    transport = SmtpImapMailTransport()
    server = with_smtp(transport, FakeSmtp())

    result = transport.send(outbound(to=()))

    assert result.accepted is False
    assert "No recipient" in result.error
    assert server.sent == []


# -- The sandbox (RISK-08) ---------------------------------------------------


def test_the_sandbox_redirects_every_message_and_says_who_it_was_for(settings):
    """End-to-end takedown testing with no third-party impact.

    The originals are preserved, because a sandbox run that discarded them
    would prove the sending and nothing about the addressing.
    """
    settings.MAIL_SANDBOX_REDIRECT = "sandbox@operator.example"

    transport = SmtpImapMailTransport()
    server = with_smtp(transport, FakeSmtp())

    result = transport.send(
        outbound(cc=("legal@client.example",), bcc=("archive@operator.example",))
    )

    assert result.accepted is True
    assert result.sandbox is True

    message, _, to_addrs = server.sent[0]
    assert to_addrs == ["sandbox@operator.example"]
    assert message["To"] == "sandbox@operator.example"
    assert message["X-Original-To"] == "abuse@registrar.example"
    assert message["X-Original-Cc"] == "legal@client.example"
    assert message["X-Original-Bcc"] == "archive@operator.example"
    assert message["X-Brand-Protection-Sandbox"] == "true"
    # Nothing reaches the real desk.
    assert "abuse@registrar.example" not in to_addrs


def test_health_names_the_sandbox_before_anything_else(settings):
    settings.MAIL_SANDBOX_REDIRECT = "sandbox@operator.example"

    health = SmtpImapMailTransport().health()

    assert health.status == "degraded"
    assert "Sandbox" in health.detail
    assert "sandbox@operator.example" in health.detail


# -- Polling -----------------------------------------------------------------


def test_a_poll_returns_replies_oldest_first_with_their_threading_intact():
    transport = SmtpImapMailTransport()
    with_imap(
        transport,
        FakeImap(
            {
                b"2": raw_message(
                    message_id="<later@registrar.example>",
                    in_reply_to="<ours-2@operator.example>",
                    date=datetime(2026, 12, 14, 11, 0, tzinfo=UTC),
                ),
                b"1": raw_message(
                    message_id="<earlier@registrar.example>",
                    in_reply_to="<ours-1@operator.example>",
                    references="<ours-1@operator.example> <ack@registrar.example>",
                    date=datetime(2026, 12, 14, 9, 0, tzinfo=UTC),
                ),
            }
        ),
    )

    received = transport.poll("takedowns@operator.example")

    assert [m.message_id for m in received] == [
        "<earlier@registrar.example>",
        "<later@registrar.example>",
    ]
    assert received[0].in_reply_to == "<ours-1@operator.example>"
    assert received[0].references == (
        "<ours-1@operator.example>",
        "<ack@registrar.example>",
    )
    assert received[0].from_address == "abuse@registrar.example"
    assert "has been removed" in received[0].body
    assert received[0].synthetic is False


def test_since_is_applied_on_the_server_and_again_here(settings):
    """IMAP's SINCE has a one-day granularity.

    The server narrows to whole days so a long-lived mailbox is not a full
    fetch every poll; the exact timestamp is applied here so the same day is
    not re-read on every poll within it.
    """
    transport = SmtpImapMailTransport()
    server = with_imap(
        transport,
        FakeImap(
            {
                b"1": raw_message(
                    message_id="<morning@registrar.example>",
                    date=datetime(2026, 12, 14, 8, 0, tzinfo=UTC),
                ),
                b"2": raw_message(
                    message_id="<evening@registrar.example>",
                    date=datetime(2026, 12, 14, 20, 0, tzinfo=UTC),
                ),
            }
        ),
    )

    since = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    received = transport.poll("takedowns@operator.example", since=since)

    assert server.searched == [("SINCE", "14-Dec-2026")]
    assert [m.message_id for m in received] == ["<evening@registrar.example>"]


def test_the_folder_is_opened_read_only():
    """A poll must not mark a provider's reply as read in a shared mailbox."""
    transport = SmtpImapMailTransport()
    server = with_imap(transport, FakeImap({b"1": raw_message()}))

    transport.poll("takedowns@operator.example")

    assert server.selected == [("INBOX", True)]


def test_a_poll_is_capped_so_a_neglected_mailbox_still_makes_progress(settings):
    settings.IMAP_MAX_PER_POLL = 2

    transport = SmtpImapMailTransport()
    with_imap(
        transport,
        FakeImap(
            {
                str(n).encode(): raw_message(
                    message_id=f"<m{n}@registrar.example>",
                    date=datetime(2026, 12, 14, n, 0, tzinfo=UTC),
                )
                for n in range(1, 6)
            }
        ),
    )

    received = transport.poll("takedowns@operator.example")

    # The newest window, not the oldest: ids come back newest-last.
    assert [m.message_id for m in received] == [
        "<m4@registrar.example>",
        "<m5@registrar.example>",
    ]


def test_polling_without_imap_configured_returns_nothing_rather_than_failing(settings):
    """A send-only deployment is half-configured, and health says so.

    Returning nothing keeps the scheduled poll from failing every ten minutes
    about a thing the operator has already been told.
    """
    settings.IMAP_HOST = ""

    assert SmtpImapMailTransport().poll("takedowns@operator.example") == ()
    assert "IMAP is not configured" in SmtpImapMailTransport().health().detail


def test_an_imap_failure_defers_the_work():
    transport = SmtpImapMailTransport()

    def explode():
        raise OSError("connection reset")

    transport._imap = explode  # type: ignore[method-assign]

    with pytest.raises(AdapterUnavailable):
        transport.poll("takedowns@operator.example")


def test_a_folder_that_will_not_open_is_an_unavailability():
    transport = SmtpImapMailTransport()
    with_imap(transport, FakeImap({}, select_ok=False))

    with pytest.raises(AdapterUnavailable) as unavailable:
        transport.poll("takedowns@operator.example")

    assert "could not be opened" in str(unavailable.value)


def test_a_malformed_message_is_skipped_rather_than_failing_the_poll():
    transport = SmtpImapMailTransport()
    with_imap(
        transport,
        FakeImap({b"1": b"\xff\xfe not a message at all", b"2": raw_message()}),
    )

    received = transport.poll("takedowns@operator.example")

    # The good one still arrives. One unparseable message must not cost a
    # provider's answer to a different case.
    assert len(received) >= 1


# -- Auto-replies, which are the absence of an outcome -----------------------


@pytest.mark.parametrize(
    "header,value",
    [
        ("Auto-Submitted", "auto-replied"),
        ("X-Autoreply", "yes"),
        ("Precedence", "bulk"),
    ],
)
def test_a_header_marking_a_message_automated_is_believed(header, value):
    """Threading a vacation responder onto a takedown as a provider response
    would move a case on no human reply at all."""
    transport = SmtpImapMailTransport()
    with_imap(
        transport,
        FakeImap(
            {
                b"1": raw_message(
                    subject="Re: abuse report",
                    body="I am away until Monday.",
                    extra_headers={header: value},
                )
            }
        ),
    )

    received = transport.poll("takedowns@operator.example")

    assert received[0].is_auto_reply is True
    assert transport.classify(received[0]).intent == "auto_reply"


def test_an_auto_reply_with_no_header_is_caught_by_its_words():
    transport = SmtpImapMailTransport()
    with_imap(
        transport,
        FakeImap(
            {
                b"1": raw_message(
                    subject="Automatic reply: your message has been received",
                    body="This is an automated response. Do not reply.",
                )
            }
        ),
    )

    received = transport.poll("takedowns@operator.example")
    assert received[0].is_auto_reply is True


def test_an_ordinary_reply_is_not_marked_automated():
    transport = SmtpImapMailTransport()
    with_imap(transport, FakeImap({b"1": raw_message()}))

    received = transport.poll("takedowns@operator.example")
    assert received[0].is_auto_reply is False


# -- Classification (AC-M3-08) -----------------------------------------------


def inbound(subject: str, body: str) -> InboundMail:
    return InboundMail(
        message_id="<x@registrar.example>",
        from_address="abuse@registrar.example",
        to=("takedowns@operator.example",),
        subject=subject,
        body=body,
        received_at=datetime(2026, 12, 14, 9, 0, tzinfo=UTC),
    )


def test_a_removal_is_recognised():
    verdict = SmtpImapMailTransport().classify(
        inbound("Resolved", "The reported content has been removed and the account suspended.")
    )
    assert verdict.intent == "removed"
    assert verdict.needs_human is False


def test_a_refusal_is_recognised():
    verdict = SmtpImapMailTransport().classify(
        inbound("No action", "The content does not violate our acceptable-use policy.")
    )
    assert verdict.intent == "rejected"


def test_a_reply_carrying_two_outcomes_is_ambiguous_rather_than_guessed():
    """"Removed" and "rejected" are opposite outcomes. Resolving this by
    whichever phrase list happens to be longer is exactly what AC-M3-08
    forbids."""
    verdict = SmtpImapMailTransport().classify(
        inbound(
            "Re: report",
            "One domain has been removed. The other does not violate our policy.",
        )
    )
    assert verdict.intent == "ambiguous"
    assert verdict.needs_human is True
    assert "more than one outcome" in verdict.reason
    assert verdict.reason_ar


def test_a_reply_with_no_outcome_language_is_ambiguous_not_an_acknowledgement():
    verdict = SmtpImapMailTransport().classify(
        inbound(
            "Re: your enquiry",
            "Thanks for getting in touch. Our policies have recently changed.",
        )
    )
    assert verdict.intent == "ambiguous"
    assert verdict.needs_human is True


def test_the_mock_and_the_live_transport_agree_on_the_same_words():
    """The argument for exercising this path against the mock is that the
    verdict does not change when the transport does."""
    from adapters.mail.mock import MockMailTransport

    message = inbound("Resolved", "The reported content has been removed.")

    live = SmtpImapMailTransport().classify(message)
    mock = MockMailTransport().classify(message)

    assert live.intent == mock.intent
    assert live.confidence == mock.confidence


# -- Deliverability (AC-M0-06) -----------------------------------------------


def stub_txt(transport: SmtpImapMailTransport, table: dict[str, list[str]]):
    transport._txt = staticmethod(lambda name: table.get(name, []))  # type: ignore[method-assign]
    return transport


def test_a_well_configured_domain_passes_all_three():
    transport = stub_txt(
        SmtpImapMailTransport(),
        {
            "operator.example": ["v=spf1 include:spf.protection.outlook.com -all"],
            "_dmarc.operator.example": ["v=DMARC1; p=quarantine; rua=mailto:d@operator.example"],
            "default._domainkey.operator.example": ["v=DKIM1; k=rsa; p=MIIB"],
        },
    )

    result = transport.verify_domain("operator.example")

    assert result["spf"] == "pass"
    assert result["dmarc"] == "quarantine"
    assert result["dkim"] == "pass"
    assert result["dkimSelectors"] == "default"


def test_two_spf_records_are_a_failure_and_the_reason_says_why():
    """RFC 7208 makes multiple SPF records a permanent error, so a receiver
    rejects every one of them — which looks like no SPF at all."""
    transport = stub_txt(
        SmtpImapMailTransport(),
        {"operator.example": ["v=spf1 include:a -all", "v=spf1 include:b -all"]},
    )

    result = transport.verify_domain("operator.example")

    assert result["spf"] == "fail"
    assert "permanent error" in result["spfDetail"]


def test_spf_ending_in_plus_all_authorises_everybody():
    transport = stub_txt(
        SmtpImapMailTransport(), {"operator.example": ["v=spf1 include:a +all"]}
    )

    result = transport.verify_domain("operator.example")

    assert result["spf"] == "fail"
    assert "+all" in result["spfDetail"]


def test_dmarc_p_none_is_reported_as_none_rather_than_as_a_pass():
    """A record that asks receivers to take no action on a failure looks like
    a pass and is not."""
    transport = stub_txt(
        SmtpImapMailTransport(),
        {
            "operator.example": ["v=spf1 -all"],
            "_dmarc.operator.example": ["v=DMARC1; p=none"],
        },
    )

    result = transport.verify_domain("operator.example")

    assert result["dmarc"] == "none"
    assert "take no action" in result["dmarcDetail"]


def test_an_unknown_dkim_selector_is_unknown_not_failed():
    """A selector cannot be discovered from DNS, so an absent one is not
    evidence that the domain does not sign. Reporting a failure here would be
    wrong in the direction that gets acted on."""
    transport = stub_txt(SmtpImapMailTransport(), {"operator.example": ["v=spf1 -all"]})

    result = transport.verify_domain("operator.example")

    assert result["dkim"] == "unknown"
    assert "cannot be discovered from DNS" in result["dkimDetail"]


def test_the_domain_defaults_to_the_sending_address(settings):
    settings.MAIL_SENDING_DOMAIN = ""
    transport = stub_txt(
        SmtpImapMailTransport(), {"operator.example": ["v=spf1 -all"]}
    )

    result = transport.verify_domain("")

    assert result["domain"] == "operator.example"


def test_an_absent_dmarc_record_fails_rather_than_being_unknown():
    transport = stub_txt(SmtpImapMailTransport(), {"operator.example": ["v=spf1 -all"]})

    result = transport.verify_domain("operator.example")

    assert result["dmarc"] == "fail"
    assert "_dmarc.operator.example" in result["dmarcDetail"]


# -- Health ------------------------------------------------------------------


def test_health_is_not_configured_without_smtp(settings):
    settings.SMTP_HOST = ""

    health = SmtpImapMailTransport().health()

    assert health.status == "not_configured"
    assert health.configured is False


def test_health_is_available_after_a_successful_send():
    transport = SmtpImapMailTransport()
    with_smtp(transport, FakeSmtp())

    transport.send(outbound())

    health = transport.health()
    assert health.status == "available"
    assert health.last_success_at is not None
    assert health.synthetic is False


def test_health_recovers_once_a_poll_succeeds_again():
    transport = SmtpImapMailTransport()
    with_smtp(transport, FakeSmtp())
    transport.send(outbound())

    def explode():
        raise OSError("reset")

    transport._imap = explode  # type: ignore[method-assign]
    with pytest.raises(AdapterUnavailable):
        transport.poll("takedowns@operator.example")
    assert transport.health().status == "degraded"

    with_imap(transport, FakeImap({b"1": raw_message()}))
    transport.poll("takedowns@operator.example")

    assert transport.health().status == "available"


def test_a_message_dated_unparseably_is_kept_rather_than_dropped():
    """A provider's answer with a broken Date is still a provider's answer."""
    transport = SmtpImapMailTransport()
    raw = raw_message().replace(b"Date: ", b"Date: not-a-date ", 1)
    with_imap(transport, FakeImap({b"1": raw}))

    received = transport.poll(
        "takedowns@operator.example", since=datetime.now(UTC) - timedelta(days=1)
    )

    assert len(received) == 1
