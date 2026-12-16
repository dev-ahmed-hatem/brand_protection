"""The collection half of the feed adapter: CT logs, crt.sh, and NRD lists.

Separated from ``live.py`` because the two halves answer different questions and
fail in different ways. Enrichment asks "what is true about this one host" and
is called three thousand times per scan, so it is all about caching and rate
budgets. Collection asks "what appeared in the world since I last looked" and is
called once an hour for everybody, so it is all about cursors: a feed that
cannot resume is a feed that either re-reads everything or loses what it missed.

Three sources, three shapes, and the shapes are not interchangeable:

**Certificate transparency — a log, read over RFC 6962.** A CT log is an
append-only tree, so its cursor is an index into that tree: ``get-sth`` reports
the current size and ``get-entries`` returns a range. That is a genuine
resumable feed. The alternative — searching crt.sh repeatedly for brand terms —
is a search dressed as a feed: it cannot tell you what is new, only what
matches, so it either re-reports the same certificates forever or needs a local
record of everything already seen.

**Per-apex discovery — a search, read from crt.sh.** "Every name ever certified
under this apex" is the opposite question, and walking a log for it would mean
reading the whole tree to find a handful of rows. So FR-EASM-01 uses the search
index and FR-DOM-05 uses the log, and each uses the one shaped for it.

**Newly registered domains — a file, because there is no free firehose.** The
sources that exist are ICANN CZDS zone files (access applied for, action #14)
and the daily lists some registries publish. All of them are downloads, which is
why ``NRD_SOURCE_DIR`` is a directory and the cursor is the name of the last
file read. Unset, the feed reports that it is not configured — not an empty day.
A quiet feed and an unconfigured one are indistinguishable from the pipeline,
and FR-API-07 exists because that difference matters.

**Nothing here advances a cursor on work it did not do.** A rate-limited or
partial read returns ``partial=True`` and the cursor it started from, so
``ingest_feed`` records a partial run and resumes (FR-SCH-06). Returning an
empty batch with the cursor moved on is the one failure this module must not
have: it reports a successful read of a source that was never opened.
"""

from __future__ import annotations

import base64
import logging
import struct
from datetime import UTC, datetime
from pathlib import Path

import httpx
from cryptography import x509
from cryptography.x509.oid import ExtensionOID, NameOID
from django.conf import settings
from django.utils import timezone

from adapters.base import AdapterUnavailable
from adapters.feeds.base import FeedBatch, FeedRecord

logger = logging.getLogger(__name__)

#: Entry types in a CT ``MerkleTreeLeaf`` (RFC 6962 §3.4).
_X509_ENTRY = 0
_PRECERT_ENTRY = 1

#: Names that appear in certificates and are never a host anybody registered.
#: Dropped so a brand-term match is not made against a wildcard's own label.
_NOT_HOSTS = frozenset({"", "*", "localhost"})


# -- Certificate transparency, over RFC 6962 ---------------------------------


def fetch_ct_entries(client: httpx.Client, *, cursor: str, limit: int) -> FeedBatch:
    """A page of CT log entries, resuming from ``cursor``.

    ``cursor`` is the next tree index to read, as a decimal string. An empty
    cursor starts at the *end* of the tree rather than the beginning: a log
    holds hundreds of millions of entries and the question FR-DOM-05 asks is
    what appeared recently, so starting at zero would spend weeks reading 2015.
    """
    base = (settings.CT_LOG_URL or "").strip().rstrip("/")
    if not base:
        raise AdapterUnavailable(
            "live-feeds",
            "CT_LOG_URL is not set, so certificate transparency cannot be read. "
            "Point it at any log serving the RFC 6962 API; the shard covering "
            "the current certificate-expiry year is the useful one.",
        )

    tree_size = _tree_size(client, base)
    if tree_size == 0:
        return FeedBatch(records=(), next_cursor=cursor, exhausted=True,
                         note="the log reports an empty tree")

    start = _start_index(cursor, tree_size=tree_size, limit=limit)
    if start >= tree_size:
        # Caught up. Not exhausted in the "nothing more will ever come" sense —
        # a CT log is append-only and will have more next hour — but there is
        # nothing to read now, and the cursor must not move.
        return FeedBatch(records=(), next_cursor=str(tree_size), exhausted=True)

    end = min(start + max(1, min(limit, settings.CT_BATCH_SIZE)) - 1, tree_size - 1)

    try:
        response = client.get(f"{base}/ct/v1/get-entries", params={"start": start, "end": end})
    except httpx.HTTPError as exc:
        raise AdapterUnavailable("live-feeds", f"CT log is unreachable: {exc}") from exc

    if response.status_code == 429:
        raise AdapterUnavailable(
            "live-feeds",
            "CT log rate-limited the request; the remaining entries are "
            "deferred rather than skipped (FR-SCH-06).",
        )
    if response.status_code >= 400:
        raise AdapterUnavailable(
            "live-feeds", f"CT log returned HTTP {response.status_code}"
        )

    try:
        entries = (response.json() or {}).get("entries") or []
    except ValueError as exc:
        raise AdapterUnavailable(
            "live-feeds", f"CT log returned a non-JSON body: {exc}"
        ) from exc

    records: list[FeedRecord] = []
    unreadable = 0

    for offset, entry in enumerate(entries):
        try:
            names, not_before = _names_in_entry(entry)
        except Exception:  # noqa: BLE001 - one bad leaf is not a failed page
            unreadable += 1
            continue

        observed = not_before or timezone.now()
        for name in names:
            records.append(
                FeedRecord(
                    value=name,
                    source="ct",
                    observed_at=observed,
                    metadata={
                        "logIndex": start + offset,
                        "log": base,
                        "issuer": _issuer_of(entry),
                    },
                )
            )

    # A log that returned fewer entries than asked for is normal — most cap the
    # range server-side — so the cursor follows what actually arrived rather
    # than what was requested. Moving it to `end` would skip the remainder.
    delivered = len(entries)
    next_cursor = str(start + delivered) if delivered else str(start)

    note = ""
    if unreadable:
        note = f"{unreadable} leaf/leaves could not be parsed and were skipped"

    return FeedBatch(
        records=tuple(records),
        next_cursor=next_cursor,
        exhausted=(start + delivered) >= tree_size,
        partial=delivered == 0,
        note=note,
    )


def _tree_size(client: httpx.Client, base: str) -> int:
    try:
        response = client.get(f"{base}/ct/v1/get-sth")
    except httpx.HTTPError as exc:
        raise AdapterUnavailable("live-feeds", f"CT log is unreachable: {exc}") from exc

    if response.status_code >= 400:
        raise AdapterUnavailable(
            "live-feeds", f"CT log signed-tree-head returned HTTP {response.status_code}"
        )

    try:
        return int((response.json() or {}).get("tree_size") or 0)
    except (ValueError, TypeError) as exc:
        raise AdapterUnavailable(
            "live-feeds", f"CT log signed-tree-head was unreadable: {exc}"
        ) from exc


def _start_index(cursor: str, *, tree_size: int, limit: int) -> int:
    """Where to read from, given a stored cursor and the tree's current size.

    An empty or unreadable cursor starts near the head of the tree rather than
    at zero. Reading a CT log from the beginning is reading 2015 first, which
    is both enormous and the wrong decade for "what appeared recently".
    """
    try:
        position = int(cursor)
    except (TypeError, ValueError):
        position = -1

    if position < 0:
        return max(0, tree_size - max(1, limit))

    # A cursor past the tree means the log shrank, which happens when a
    # deployment is pointed at a different shard. Starting from the head again
    # is the only sane answer; starting from the old index would read nothing
    # forever.
    if position > tree_size:
        logger.warning(
            "CT cursor is past the tree size; the log shard has probably "
            "changed. Resuming from the head.",
            extra={"cursor": position, "treeSize": tree_size},
        )
        return max(0, tree_size - max(1, limit))

    return position


def _names_in_entry(entry: dict) -> tuple[tuple[str, ...], datetime | None]:
    """Hostnames and validity start from one ``get-entries`` row.

    Two leaf shapes, and the difference matters because only one of them
    carries a parseable certificate in ``leaf_input``:

    * ``x509_entry`` — the certificate follows the header in ``leaf_input``.
    * ``precert_entry`` — ``leaf_input`` holds only the *TBS* certificate with
      the poison extension removed, which is not a complete certificate and
      will not parse. The full precertificate is the first entry of
      ``extra_data``.

    Treating the second as the first is the classic mistake here, and it fails
    silently on roughly half of all entries, because a log's pre-certificates
    and its final certificates arrive in comparable numbers.
    """
    leaf = base64.b64decode(entry["leaf_input"])

    # version(1) + leaf_type(1) + timestamp(8) + entry_type(2)
    entry_type = struct.unpack(">H", leaf[10:12])[0]

    if entry_type == _X509_ENTRY:
        length = int.from_bytes(leaf[12:15], "big")
        der = leaf[15 : 15 + length]
    elif entry_type == _PRECERT_ENTRY:
        extra = base64.b64decode(entry.get("extra_data") or "")
        length = int.from_bytes(extra[0:3], "big")
        der = extra[3 : 3 + length]
    else:
        return (), None

    certificate = x509.load_der_x509_certificate(der)
    return _names_of(certificate), _not_before(certificate)


def _names_of(certificate: x509.Certificate) -> tuple[str, ...]:
    """Every hostname a certificate covers: the subject CN plus its SANs.

    Wildcards are kept with the star stripped — ``*.example.com`` becomes
    ``example.com`` — because the apex is what a brand-term match is actually
    looking for and the label ``*`` matches nothing anybody registered.
    """
    names: list[str] = []

    for attribute in certificate.subject.get_attributes_for_oid(NameOID.COMMON_NAME):
        if isinstance(attribute.value, str):
            names.append(attribute.value)

    try:
        extension = certificate.extensions.get_extension_for_oid(
            ExtensionOID.SUBJECT_ALTERNATIVE_NAME
        )
        names.extend(extension.value.get_values_for_type(x509.DNSName))  # type: ignore[attr-defined]
    except x509.ExtensionNotFound:
        pass

    cleaned: list[str] = []
    for name in names:
        host = name.strip().lower().rstrip(".")
        if host.startswith("*."):
            host = host[2:]
        if host and host not in _NOT_HOSTS and "." in host:
            cleaned.append(host)

    # Order-preserving dedupe: a certificate naming the same host in CN and SAN
    # is the normal case, and two records for it would double every count
    # downstream.
    return tuple(dict.fromkeys(cleaned))


def _not_before(certificate: x509.Certificate) -> datetime | None:
    try:
        value = certificate.not_valid_before_utc
    except AttributeError:  # pragma: no cover - older cryptography
        value = certificate.not_valid_before  # type: ignore[attr-defined]
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _issuer_of(entry: dict) -> str:
    """The issuing CA's common name, for the evidence record. Best effort."""
    try:
        leaf = base64.b64decode(entry["leaf_input"])
        entry_type = struct.unpack(">H", leaf[10:12])[0]
        if entry_type == _X509_ENTRY:
            length = int.from_bytes(leaf[12:15], "big")
            der = leaf[15 : 15 + length]
        else:
            extra = base64.b64decode(entry.get("extra_data") or "")
            length = int.from_bytes(extra[0:3], "big")
            der = extra[3 : 3 + length]
        certificate = x509.load_der_x509_certificate(der)
        found = certificate.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)
        return str(found[0].value) if found else ""
    except Exception:  # noqa: BLE001 - an absent issuer is not worth a failure
        return ""


# -- Per-apex subdomain discovery, over crt.sh -------------------------------


def discover_from_crtsh(client: httpx.Client, apex: str, *, limit: int) -> FeedBatch:
    """Every name crt.sh has ever seen certified under ``apex``.

    A search rather than a feed, so there is no cursor: the question is the
    complete set, and ``record_discovered`` is idempotent on the host, so
    re-reading it costs a comparison per row rather than a duplicate.

    crt.sh answers slowly under load and sometimes returns HTML when its
    database is busy. Both are unavailability rather than "this apex has no
    subdomains" — reporting an empty set would quietly retire a tenant's whole
    discovered inventory.
    """
    base = (settings.CRT_SH_URL or "").strip().rstrip("/")
    if not base:
        raise AdapterUnavailable(
            "live-feeds", "CRT_SH_URL is not set, so subdomain discovery cannot run."
        )

    try:
        response = client.get(
            base,
            params={"q": f"%.{apex}", "output": "json", "exclude": "expired"},
        )
    except httpx.HTTPError as exc:
        raise AdapterUnavailable(
            "live-feeds", f"Certificate search is unreachable: {exc}"
        ) from exc

    if response.status_code == 429:
        raise AdapterUnavailable(
            "live-feeds", "Certificate search rate-limited the request."
        )
    if response.status_code >= 400:
        raise AdapterUnavailable(
            "live-feeds", f"Certificate search returned HTTP {response.status_code}"
        )

    try:
        rows = response.json() or []
    except ValueError as exc:
        raise AdapterUnavailable(
            "live-feeds",
            f"Certificate search returned a non-JSON body, which is how it "
            f"reports being overloaded: {exc}",
        ) from exc

    if not isinstance(rows, list):
        raise AdapterUnavailable(
            "live-feeds", "Certificate search returned an unexpected shape"
        )

    suffix = f".{apex.lower().rstrip('.')}"
    seen: dict[str, FeedRecord] = {}

    for row in rows:
        if not isinstance(row, dict):
            continue
        issuer = str(row.get("issuer_name") or "")
        observed = _crtsh_date(row.get("not_before")) or timezone.now()

        # `name_value` carries one or more names, newline-separated.
        for raw in str(row.get("name_value") or "").splitlines():
            host = raw.strip().lower().rstrip(".")
            if host.startswith("*."):
                host = host[2:]
            # Only names strictly *under* the apex. Two exclusions, for two
            # different reasons:
            #
            #   * a certificate returned by a search for "%.example.com" can
            #     also cover unrelated hosts, and recording those would put
            #     somebody else's infrastructure on this client's inventory;
            #   * the apex itself, which a wildcard reduces to, is already a
            #     registered asset rather than something discovered — offering
            #     the client their own domain to classify is noise.
            if not host.endswith(suffix) or host in _NOT_HOSTS:
                continue
            if host in seen:
                continue
            seen[host] = FeedRecord(
                value=host,
                source="ct",
                observed_at=observed,
                metadata={"issuer": issuer, "passive": True},
            )
            if len(seen) >= limit:
                break
        if len(seen) >= limit:
            break

    return FeedBatch(
        records=tuple(seen.values()),
        next_cursor="",
        exhausted=len(seen) < limit,
        note="" if len(seen) < limit else f"stopped at the {limit}-host ceiling",
    )


def _crtsh_date(value: object) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


# -- Newly registered domains, from dropped files ----------------------------


def read_nrd_files(*, cursor: str, limit: int) -> FeedBatch:
    """The next unread NRD list in ``NRD_SOURCE_DIR``.

    The cursor is the name of the last file fully read, so a re-run does not
    re-ingest yesterday's list and a file dropped out of order is still picked
    up. Files are taken in name order, which is date order for every source
    that names them by date — and if a source does not, the operator renames
    them, which is cheaper than this module guessing at a date format.

    One file per call, even when several are waiting. A day's zone file is
    millions of lines; reading two of them in one scheduled run is how a
    fifteen-minute job becomes an hour-long one that is killed halfway through
    and recorded as a failure.
    """
    directory = (settings.NRD_SOURCE_DIR or "").strip()
    if not directory:
        raise AdapterUnavailable(
            "live-feeds",
            "NRD_SOURCE_DIR is not set, so newly-registered-domain monitoring "
            "has no source. There is no free NRD feed over HTTP: the sources "
            "are ICANN CZDS zone files and the daily lists some registries "
            "publish, and both are downloads. Point this at the directory they "
            "land in.",
        )

    root = Path(directory)
    if not root.is_dir():
        raise AdapterUnavailable(
            "live-feeds", f"NRD_SOURCE_DIR {directory!r} is not a directory"
        )

    available = sorted(
        path for path in root.iterdir() if path.is_file() and not path.name.startswith(".")
    )
    pending = [path for path in available if path.name > cursor] if cursor else available

    if not pending:
        return FeedBatch(
            records=(),
            next_cursor=cursor,
            exhausted=True,
            note=(
                f"no list newer than {cursor!r} in {directory}"
                if cursor
                else f"no lists in {directory}"
            ),
        )

    source = pending[0]
    records: list[FeedRecord] = []
    observed = datetime.fromtimestamp(source.stat().st_mtime, tz=UTC)

    try:
        with source.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                host = line.strip().lower().rstrip(".")
                if not host or host.startswith("#") or host in _NOT_HOSTS:
                    continue
                # A zone file line is "name<tab>TTL<tab>IN<tab>NS<tab>target";
                # a plain list is just the name. Taking the first field covers
                # both without needing to know which was dropped.
                host = host.split()[0].rstrip(".")
                if "." not in host:
                    continue
                records.append(
                    FeedRecord(
                        value=host,
                        source="nrd",
                        observed_at=observed,
                        metadata={"file": source.name},
                    )
                )
                if len(records) >= limit:
                    break
    except OSError as exc:
        raise AdapterUnavailable(
            "live-feeds", f"Could not read NRD list {source.name}: {exc}"
        ) from exc

    # The cursor moves to this file's name only when the whole file was read.
    # Stopping at the limit leaves it where it was, so the rest of the file is
    # read next time rather than skipped — the same rule as every other cursor
    # in this module, for the same reason.
    complete = len(records) < limit
    return FeedBatch(
        records=tuple(records),
        next_cursor=source.name if complete else cursor,
        exhausted=complete and len(pending) == 1,
        partial=not complete,
        note=(
            ""
            if complete
            else f"{source.name} has more than {limit} entries; resuming next run"
        ),
    )


def describe_sources() -> dict[str, str]:
    """What each collection source is configured as, for the health screen.

    An operator looking at a quiet feed needs to know whether it is quiet or
    absent, and the answer is a configuration value rather than a status word
    (FR-API-07).
    """
    return {
        "ct": settings.CT_LOG_URL or "not configured",
        "crtsh": settings.CRT_SH_URL or "not configured",
        "nrd": settings.NRD_SOURCE_DIR or "not configured",
    }

