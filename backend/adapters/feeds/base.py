"""Collection and enrichment interface: CT, NRD, RDAP, DNS, URL reputation.

One interface covers all five because they are consumed as a single step in
the scan pipeline and because they share a failure mode: every one of them is
a third party on a free tier (A-17), so every one of them can rate-limit or
disappear, and the pipeline has to carry on with whatever did answer. That is
why :class:`FeedBatch` reports ``partial`` rather than raising — a scan run
with four of five sources is a ``partial`` run with real findings in it, not a
failure (see ScanRun.Status).

Everything returned from here is **untrusted data** (Specification §4, trust
boundary). It is never interpreted as an instruction, never rendered as
executable content, and never passed to an LLM outside a data delimiter. The
dataclasses below are therefore plain values, with no behaviour that could be
influenced by their content.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol, runtime_checkable

from adapters.base import Adapter, AdapterHealth


@dataclass(frozen=True, slots=True)
class FeedRecord:
    """One observation from a collection feed."""

    value: str
    source: str  # ct | nrd
    observed_at: datetime
    #: Issuer, log name, zone file date, SANs — whatever the source gave us.
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class FeedBatch:
    """A page of records, with the cursor to resume from."""

    records: tuple[FeedRecord, ...]
    next_cursor: str
    exhausted: bool = False
    #: True when the source answered incompletely — a rate limit, a partial
    #: page. The caller records a partial scan run rather than a failure.
    partial: bool = False
    note: str = ""


@dataclass(frozen=True, slots=True)
class DnsAnswer:
    host: str
    resolves: bool
    a_records: tuple[str, ...] = ()
    aaaa_records: tuple[str, ...] = ()
    mx_records: tuple[str, ...] = ()
    ns_records: tuple[str, ...] = ()
    cname: str = ""
    txt_records: tuple[str, ...] = ()
    checked_at: datetime | None = None
    synthetic: bool = False


@dataclass(frozen=True, slots=True)
class RdapAnswer:
    """Registration data. Fields are optional because RDAP responses vary.

    ``registrant`` is routinely redacted by the registrar, and a redacted
    registrant is a meaningful observation rather than missing data — so it is
    an empty string with ``registrant_redacted`` set, not None.
    """

    domain: str
    registered: bool
    registrar: str = ""
    registrant: str = ""
    registrant_redacted: bool = False
    registered_at: datetime | None = None
    expires_at: datetime | None = None
    updated_at: datetime | None = None
    nameservers: tuple[str, ...] = ()
    country: str = ""
    raw: dict[str, object] = field(default_factory=dict)
    synthetic: bool = False


@dataclass(frozen=True, slots=True)
class TlsAnswer:
    host: str
    has_certificate: bool
    issuer: str = ""
    subject: str = ""
    sans: tuple[str, ...] = ()
    not_before: datetime | None = None
    not_after: datetime | None = None
    first_seen_at: datetime | None = None
    synthetic: bool = False


@dataclass(frozen=True, slots=True)
class NetworkAnswer:
    """ASN and geolocation for a resolved address."""

    ip: str
    asn: str = ""
    as_name: str = ""
    country: str = ""
    synthetic: bool = False


@dataclass(frozen=True, slots=True)
class ReputationAnswer:
    """Free-tier enrichment (URLScan, VirusTotal).

    ``verdict`` is deliberately coarse. These sources disagree with each other
    and with themselves over time, so the scoring engine uses this as one
    weighted factor among many rather than as a decision.
    """

    url: str
    verdict: str = "unknown"  # malicious | suspicious | harmless | unknown
    detections: int = 0
    total_engines: int = 0
    categories: tuple[str, ...] = ()
    scanned_at: datetime | None = None
    synthetic: bool = False


@runtime_checkable
class FeedProvider(Protocol):
    """What a collection and enrichment implementation must offer."""

    name: str
    synthetic: bool

    def health(self) -> AdapterHealth: ...

    # ── Collection ────────────────────────────────────────────────────────

    def fetch_certificate_transparency(
        self, *, cursor: str = "", limit: int = 500
    ) -> FeedBatch:
        """New certificates since ``cursor``.

        Read once globally, never per tenant: the stream is the same for
        everybody and reading it per tenant would multiply external request
        volume by the tenant count and breach the free-tier limits A-17
        depends on. Matching against each tenant's assets happens downstream.
        """
        ...

    def fetch_newly_registered_domains(
        self, *, cursor: str = "", limit: int = 500
    ) -> FeedBatch:
        """Domains from the newly-registered-domain zone files."""
        ...

    def discover_subdomains(self, apex: str, *, limit: int = 200) -> FeedBatch:
        """Passive subdomain discovery for EASM (D-16: passive only)."""
        ...

    # ── Enrichment ────────────────────────────────────────────────────────

    def resolve_dns(self, host: str) -> DnsAnswer: ...

    def lookup_rdap(self, domain: str) -> RdapAnswer: ...

    def inspect_tls(self, host: str) -> TlsAnswer: ...

    def lookup_network(self, ip: str) -> NetworkAnswer: ...

    def check_reputation(self, url: str) -> ReputationAnswer: ...


class BaseFeedProvider(Adapter):
    """Default refusals, so a partial implementation fails loudly.

    A provider that silently returned empty results for a source it had not
    implemented would look exactly like a quiet feed, and FR-API-07 exists
    because that distinction matters.
    """

    name = "feeds"

    def fetch_certificate_transparency(self, *, cursor: str = "", limit: int = 500) -> FeedBatch:
        raise NotImplementedError(f"{self.name} does not implement CT collection")

    def fetch_newly_registered_domains(self, *, cursor: str = "", limit: int = 500) -> FeedBatch:
        raise NotImplementedError(f"{self.name} does not implement NRD collection")

    def discover_subdomains(self, apex: str, *, limit: int = 200) -> FeedBatch:
        raise NotImplementedError(f"{self.name} does not implement subdomain discovery")

    def resolve_dns(self, host: str) -> DnsAnswer:
        raise NotImplementedError(f"{self.name} does not implement DNS resolution")

    def lookup_rdap(self, domain: str) -> RdapAnswer:
        raise NotImplementedError(f"{self.name} does not implement RDAP lookup")

    def inspect_tls(self, host: str) -> TlsAnswer:
        raise NotImplementedError(f"{self.name} does not implement TLS inspection")

    def lookup_network(self, ip: str) -> NetworkAnswer:
        raise NotImplementedError(f"{self.name} does not implement network lookup")

    def check_reputation(self, url: str) -> ReputationAnswer:
        raise NotImplementedError(f"{self.name} does not implement reputation lookup")
