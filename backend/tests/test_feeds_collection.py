"""The collection half: CT logs over RFC 6962, crt.sh search, and NRD lists.

Nothing here touches the network. HTTP goes through an ``httpx.MockTransport``
and the NRD source is a ``tmp_path`` directory, which is what that source really
is — a place files are dropped.

The certificates are real ones, generated in-process. Using fixtures recorded
from a log would test the parser against whatever shape happened to be captured;
building them here means the two leaf forms — a final certificate and a
pre-certificate — are each constructed deliberately, and the second is the one
that matters: ``leaf_input`` for a pre-certificate holds only a TBS certificate
and will not parse, so an implementation that treats the two alike fails
silently on roughly half of every log.

The other thing these tests exist for is the cursor. A feed that advances its
cursor over work it did not do reports a successful read of a source that was
never opened, and the pipeline has no way to notice.
"""

from __future__ import annotations

import base64
import struct
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from adapters.base import AdapterUnavailable
from adapters.feeds.collection import (
    discover_from_crtsh,
    fetch_ct_entries,
    read_nrd_files,
)

#: One key for every certificate in this module. Generating an RSA key is the
#: slowest thing here by a wide margin, and the key is not what is under test.
_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(autouse=True)
def _configured(settings):
    settings.CT_LOG_URL = "https://ct.example/log"
    settings.CT_BATCH_SIZE = 256
    settings.CRT_SH_URL = "https://crt.example"
    settings.NRD_SOURCE_DIR = ""


def certificate(
    *names: str, issuer: str = "Example CA R3", not_before: datetime | None = None
) -> x509.Certificate:
    """A certificate covering ``names``: the first as CN, all of them as SANs."""
    start = not_before or datetime(2026, 12, 1, tzinfo=UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0])]))
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, issuer)]))
        .public_key(_KEY.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(start)
        .not_valid_after(start + timedelta(days=90))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName(n) for n in names]),
            critical=False,
        )
    )
    return builder.sign(_KEY, hashes.SHA256())


def x509_leaf(cert: x509.Certificate) -> dict[str, str]:
    """A ``get-entries`` row for a final certificate.

    ``MerkleTreeLeaf``: version(1) + leaf_type(1) + timestamp(8) +
    entry_type(2) + length(3) + DER.
    """
    der = cert.public_bytes(serialization.Encoding.DER)
    leaf = (
        bytes([0, 0])
        + struct.pack(">Q", 1765000000000)
        + struct.pack(">H", 0)
        + len(der).to_bytes(3, "big")
        + der
    )
    return {"leaf_input": base64.b64encode(leaf).decode(), "extra_data": ""}


def precert_leaf(cert: x509.Certificate) -> dict[str, str]:
    """A ``get-entries`` row for a pre-certificate.

    The shape that catches people out: ``leaf_input`` carries the issuer key
    hash and a *TBS* certificate, which is not a parseable certificate. The
    full pre-certificate is the first entry of ``extra_data``.
    """
    der = cert.public_bytes(serialization.Encoding.DER)
    leaf = (
        bytes([0, 0])
        + struct.pack(">Q", 1765000000000)
        + struct.pack(">H", 1)
        + bytes(32)  # issuer_key_hash
        + len(cert.tbs_certificate_bytes).to_bytes(3, "big")
        + cert.tbs_certificate_bytes
    )
    extra = len(der).to_bytes(3, "big") + der
    return {
        "leaf_input": base64.b64encode(leaf).decode(),
        "extra_data": base64.b64encode(extra).decode(),
    }


def ct_client(*, tree_size: int, entries: list[dict], status: int = 200):
    """A client answering ``get-sth`` and ``get-entries``.

    Returns the client and the list of query strings it was asked for, because
    *which range* was requested is most of what the cursor logic does.
    """
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if request.url.path.endswith("/get-sth"):
            return httpx.Response(200, json={"tree_size": tree_size, "timestamp": 1})
        if status != 200:
            return httpx.Response(status, json={"error": "nope"})
        return httpx.Response(200, json={"entries": entries})

    return httpx.Client(transport=httpx.MockTransport(handle)), asked


# -- Certificate transparency ------------------------------------------------


def test_a_final_certificate_yields_its_common_name_and_sans():
    cert = certificate("alnoor-login.com", "www.alnoor-login.com")
    client, _ = ct_client(tree_size=1000, entries=[x509_leaf(cert)])

    batch = fetch_ct_entries(client, cursor="500", limit=10)

    assert [r.value for r in batch.records] == [
        "alnoor-login.com",
        "www.alnoor-login.com",
    ]
    assert batch.records[0].source == "ct"
    assert batch.records[0].metadata["issuer"] == "Example CA R3"
    assert batch.records[0].metadata["logIndex"] == 500


def test_a_precertificate_is_read_from_extra_data_not_from_the_leaf():
    """The leaf holds a TBS certificate, which will not parse.

    An implementation that treated the two leaf types alike would drop every
    pre-certificate, and a log's pre-certificates and final certificates arrive
    in comparable numbers — so it would lose roughly half the feed without ever
    raising anything.
    """
    cert = certificate("tahweel-pay.net")
    client, _ = ct_client(tree_size=1000, entries=[precert_leaf(cert)])

    batch = fetch_ct_entries(client, cursor="0", limit=10)

    assert [r.value for r in batch.records] == ["tahweel-pay.net"]


def test_a_wildcard_is_recorded_as_its_apex():
    """``*`` is not a label anybody registered, and the apex is what a
    brand-term match is looking for.

    Note the difference from per-apex discovery, where the apex is excluded:
    there it is the client's own registered asset, and here it is a host that
    appeared in the world and may be somebody's typosquat.
    """
    cert = certificate("*.almasar-secure.com")
    client, _ = ct_client(tree_size=10, entries=[x509_leaf(cert)])

    batch = fetch_ct_entries(client, cursor="0", limit=10)

    assert [r.value for r in batch.records] == ["almasar-secure.com"]


def test_a_name_in_both_cn_and_san_is_recorded_once():
    """The normal case. Two records for it would double every count downstream."""
    cert = certificate("saafi-capital.co", "saafi-capital.co")
    client, _ = ct_client(tree_size=10, entries=[x509_leaf(cert)])

    batch = fetch_ct_entries(client, cursor="0", limit=10)

    assert [r.value for r in batch.records] == ["saafi-capital.co"]


def test_the_observed_time_is_the_certificates_own_validity_start():
    when = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)
    cert = certificate("dated.example", not_before=when)
    client, _ = ct_client(tree_size=10, entries=[x509_leaf(cert)])

    batch = fetch_ct_entries(client, cursor="0", limit=10)

    assert batch.records[0].observed_at == when


def test_an_unparseable_leaf_is_skipped_and_counted_not_fatal():
    good = x509_leaf(certificate("good.example"))
    bad = {"leaf_input": base64.b64encode(b"\x00\x00" + bytes(20)).decode()}
    client, _ = ct_client(tree_size=10, entries=[bad, good])

    batch = fetch_ct_entries(client, cursor="0", limit=10)

    assert [r.value for r in batch.records] == ["good.example"]
    assert "could not be parsed" in batch.note


# -- The cursor, which is the whole point ------------------------------------


def test_an_empty_cursor_starts_near_the_head_of_the_tree():
    """A log holds hundreds of millions of entries.

    Starting at zero would spend weeks reading 2015, which is both enormous and
    the wrong decade for "what appeared recently".
    """
    client, asked = ct_client(tree_size=500_000_000, entries=[])

    fetch_ct_entries(client, cursor="", limit=100)

    entries_request = [url for url in asked if "get-entries" in url][0]
    assert "start=499999900" in entries_request
    assert "end=499999999" in entries_request


def test_the_cursor_follows_what_arrived_not_what_was_asked_for():
    """Logs cap the range server-side and return fewer without complaint.

    Moving the cursor to the requested end would skip everything the log
    declined to send.
    """
    entries = [x509_leaf(certificate(f"h{n}.example")) for n in range(3)]
    client, _ = ct_client(tree_size=1000, entries=entries)

    batch = fetch_ct_entries(client, cursor="100", limit=256)

    assert batch.next_cursor == "103"


def test_a_log_that_returns_nothing_leaves_the_cursor_alone_and_says_partial():
    client, _ = ct_client(tree_size=1000, entries=[])

    batch = fetch_ct_entries(client, cursor="100", limit=10)

    assert batch.records == ()
    assert batch.next_cursor == "100"
    assert batch.partial is True


def test_being_caught_up_is_not_a_partial_read():
    """There is nothing to read now; there will be more next hour."""
    client, _ = ct_client(tree_size=1000, entries=[])

    batch = fetch_ct_entries(client, cursor="1000", limit=10)

    assert batch.records == ()
    assert batch.next_cursor == "1000"
    assert batch.exhausted is True
    assert batch.partial is False


def test_a_cursor_past_the_tree_resumes_from_the_head():
    """Happens when a deployment is pointed at a different log shard.

    Keeping the old index would read nothing, forever, and look like a quiet
    feed.
    """
    client, asked = ct_client(tree_size=1000, entries=[])

    fetch_ct_entries(client, cursor="9999999", limit=50)

    entries_request = [url for url in asked if "get-entries" in url][0]
    assert "start=950" in entries_request


def test_an_empty_tree_is_reported_without_moving_the_cursor():
    """A log outside its shard's expiry range answers with an empty tree."""
    client, _ = ct_client(tree_size=0, entries=[])

    batch = fetch_ct_entries(client, cursor="42", limit=10)

    assert batch.records == ()
    assert batch.next_cursor == "42"
    assert "empty tree" in batch.note


@pytest.mark.parametrize("status", [429, 500, 503])
def test_a_rate_limit_or_outage_defers_rather_than_returning_nothing(status):
    client, _ = ct_client(tree_size=1000, entries=[], status=status)

    with pytest.raises(AdapterUnavailable):
        fetch_ct_entries(client, cursor="0", limit=10)


def test_an_unconfigured_log_refuses_and_names_the_setting(settings):
    settings.CT_LOG_URL = ""
    client, _ = ct_client(tree_size=0, entries=[])

    with pytest.raises(AdapterUnavailable) as refused:
        fetch_ct_entries(client, cursor="", limit=10)

    assert "CT_LOG_URL" in str(refused.value)


# -- Per-apex discovery over crt.sh ------------------------------------------


def crtsh_client(payload, *, status: int = 200, text: str = ""):
    def handle(request: httpx.Request) -> httpx.Response:
        if text:
            return httpx.Response(status, text=text)
        return httpx.Response(status, json=payload)

    return httpx.Client(transport=httpx.MockTransport(handle))


def test_discovery_returns_every_name_under_the_apex():
    client = crtsh_client(
        [
            {
                "name_value": "mail.alnoor.com.sa\nvpn.alnoor.com.sa",
                "issuer_name": "C=US, O=Let's Encrypt, CN=R3",
                "not_before": "2026-11-20T08:00:00",
            },
            {
                "name_value": "*.alnoor.com.sa",
                "issuer_name": "CN=DigiCert",
                "not_before": "2026-10-01T00:00:00",
            },
        ]
    )

    batch = discover_from_crtsh(client, "alnoor.com.sa", limit=50)

    # The apex itself is absent, and deliberately: a wildcard reduces to it,
    # and it is already a registered asset rather than something discovered.
    # Offering a client their own domain to classify is noise on the one screen
    # where they are being asked to tell us what is theirs.
    assert sorted(r.value for r in batch.records) == [
        "mail.alnoor.com.sa",
        "vpn.alnoor.com.sa",
    ]
    assert all(r.metadata["passive"] is True for r in batch.records)
    assert batch.next_cursor == ""  # a search has no cursor


def test_a_name_outside_the_apex_is_not_attributed_to_this_tenant():
    """A certificate covering several unrelated hosts is ordinary.

    Recording them here would attribute somebody else's infrastructure to this
    client, on their own asset inventory screen.
    """
    client = crtsh_client(
        [{"name_value": "mail.alnoor.com.sa\nunrelated.example.net", "issuer_name": ""}]
    )

    batch = discover_from_crtsh(client, "alnoor.com.sa", limit=50)

    assert [r.value for r in batch.records] == ["mail.alnoor.com.sa"]


def test_discovery_is_capped_and_says_so():
    rows = [{"name_value": f"h{n}.alnoor.com.sa", "issuer_name": ""} for n in range(10)]
    client = crtsh_client(rows)

    batch = discover_from_crtsh(client, "alnoor.com.sa", limit=3)

    assert len(batch.records) == 3
    assert batch.exhausted is False
    assert "ceiling" in batch.note


def test_an_html_body_is_an_outage_rather_than_an_empty_apex():
    """crt.sh returns HTML when its database is busy.

    Reading that as "this apex has no subdomains" would quietly retire a
    tenant's whole discovered inventory.
    """
    client = crtsh_client(None, text="<html>502 Bad Gateway</html>")

    with pytest.raises(AdapterUnavailable) as unavailable:
        discover_from_crtsh(client, "alnoor.com.sa", limit=50)

    assert "overloaded" in str(unavailable.value)


def test_discovery_rate_limited_is_an_unavailability():
    client = crtsh_client([], status=429)

    with pytest.raises(AdapterUnavailable):
        discover_from_crtsh(client, "alnoor.com.sa", limit=50)


# -- Newly registered domains, from dropped files ----------------------------


def test_an_unconfigured_nrd_source_explains_why_there_is_no_feed(settings):
    settings.NRD_SOURCE_DIR = ""

    with pytest.raises(AdapterUnavailable) as refused:
        read_nrd_files(cursor="", limit=100)

    assert "NRD_SOURCE_DIR" in str(refused.value)
    assert "CZDS" in str(refused.value)


def test_a_list_is_read_and_the_cursor_becomes_its_name(settings, tmp_path):
    (tmp_path / "2026-12-13.txt").write_text(
        "# dropped by the CZDS fetcher\nalnoor-verify.com\ntahweel-pay.net\n",
        encoding="utf-8",
    )
    settings.NRD_SOURCE_DIR = str(tmp_path)

    batch = read_nrd_files(cursor="", limit=100)

    assert [r.value for r in batch.records] == ["alnoor-verify.com", "tahweel-pay.net"]
    assert all(r.source == "nrd" for r in batch.records)
    assert batch.next_cursor == "2026-12-13.txt"
    assert batch.exhausted is True


def test_a_zone_file_line_is_reduced_to_its_name(settings, tmp_path):
    """A zone file is "name<tab>TTL<tab>IN<tab>NS<tab>target"; a plain list is
    just the name. Taking the first field covers both."""
    (tmp_path / "zone.txt").write_text(
        "alnoor-verify.com.\t3600\tIN\tNS\tns1.registrar.example.\n", encoding="utf-8"
    )
    settings.NRD_SOURCE_DIR = str(tmp_path)

    batch = read_nrd_files(cursor="", limit=100)

    assert [r.value for r in batch.records] == ["alnoor-verify.com"]


def test_only_lists_newer_than_the_cursor_are_read(settings, tmp_path):
    (tmp_path / "2026-12-12.txt").write_text("old.example\n", encoding="utf-8")
    (tmp_path / "2026-12-13.txt").write_text("new.example\n", encoding="utf-8")
    settings.NRD_SOURCE_DIR = str(tmp_path)

    batch = read_nrd_files(cursor="2026-12-12.txt", limit=100)

    assert [r.value for r in batch.records] == ["new.example"]
    assert batch.next_cursor == "2026-12-13.txt"


def test_one_file_per_call_even_when_several_are_waiting(settings, tmp_path):
    """A day's zone file is millions of lines.

    Reading two in one scheduled run is how a fifteen-minute job becomes an
    hour-long one that is killed halfway and recorded as a failure.
    """
    (tmp_path / "a.txt").write_text("one.example\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("two.example\n", encoding="utf-8")
    settings.NRD_SOURCE_DIR = str(tmp_path)

    batch = read_nrd_files(cursor="", limit=100)

    assert [r.value for r in batch.records] == ["one.example"]
    assert batch.next_cursor == "a.txt"
    assert batch.exhausted is False  # b.txt is still waiting


def test_a_file_longer_than_the_limit_leaves_the_cursor_where_it_was(
    settings, tmp_path
):
    """Advancing it would skip the rest of the file, permanently."""
    (tmp_path / "big.txt").write_text(
        "".join(f"h{n}.example\n" for n in range(10)), encoding="utf-8"
    )
    settings.NRD_SOURCE_DIR = str(tmp_path)

    batch = read_nrd_files(cursor="", limit=4)

    assert len(batch.records) == 4
    assert batch.next_cursor == ""
    assert batch.partial is True
    assert "resuming next run" in batch.note


def test_nothing_new_is_reported_without_moving_the_cursor(settings, tmp_path):
    (tmp_path / "a.txt").write_text("one.example\n", encoding="utf-8")
    settings.NRD_SOURCE_DIR = str(tmp_path)

    batch = read_nrd_files(cursor="a.txt", limit=100)

    assert batch.records == ()
    assert batch.next_cursor == "a.txt"
    assert batch.exhausted is True
    assert "no list newer than" in batch.note


def test_a_missing_directory_is_an_unavailability_not_an_empty_day(settings, tmp_path):
    settings.NRD_SOURCE_DIR = str(tmp_path / "does-not-exist")

    with pytest.raises(AdapterUnavailable) as refused:
        read_nrd_files(cursor="", limit=100)

    assert "not a directory" in str(refused.value)


def test_hidden_files_are_ignored(settings, tmp_path):
    """Partial downloads land as dotfiles."""
    (tmp_path / ".2026-12-13.txt.part").write_text("half.example\n", encoding="utf-8")
    settings.NRD_SOURCE_DIR = str(tmp_path)

    batch = read_nrd_files(cursor="", limit=100)

    assert batch.records == ()
