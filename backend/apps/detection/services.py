"""The detection pipeline — the core loop of the platform.

One pass, per tenant:

    permutations + feed records
        -> candidates
        -> drop allowlisted / suppressed / unregistered
        -> enrich (RDAP, DNS, TLS, network, reputation)
        -> capture
        -> score (explainable rules)
        -> open or update a case
        -> store evidence
        -> request agent enrichment (high and critical only)

Four things about the shape of this module are deliberate.

**A candidate is recorded even when it is rejected.** The rejection reason is
data (Architecture §4.1), and "why did we not raise this?" is asked far more
often than it sounds.

**An unavailable adapter degrades; it does not fail.** FR-AI-10 requires
detection, scoring and case creation to continue when the model gateway is
down, and FR-SCH-06 requires rate-limited work to be deferred rather than
dropped. So every adapter call is guarded and the run is recorded as
``partial``, with real findings in it.

**Enrichment is ordered cheapest-first.** An unregistered domain costs one
RDAP lookup and stops there; a capture only happens for something that
resolves. At 3,000 permutations per brand term this is the difference between
a scan that fits the budget and one that does not.

**Agents run last and only on what matters.** Architecture §7.5 restricts
agent enrichment to high and critical findings, so the rule engine handles the
long tail at zero marginal cost.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from adapters.base import AdapterUnavailable, capture_provider, feed_provider
from apps.assets.services import (
    check_suppressed,
    is_allowlisted,
    normalise,
    suppression_fingerprint,
)
from apps.common.crypto import sha256_hex
from apps.common.enums import (
    SEVERITY_RANK,
    AbuseType,
    AssetType,
    CandidateSource,
    DetectionSource,
    HostingState,
)
from apps.common.errors import Conflict
from apps.detection.permutations import generate, generate_for_term, is_confusable
from apps.scoring.engine import Observation, hamming_distance
from apps.scoring.services import apply_score

from .models import Candidate, FeedCursor, Finding, ScanRun

logger = logging.getLogger(__name__)

#: Rejection reasons. Stored, filtered on, and shown in the operations screen.
REJECT_ALLOWLISTED = "allowlisted"
REJECT_SUPPRESSED = "suppressed"
REJECT_UNREGISTERED = "unregistered"
REJECT_BELOW_THRESHOLD = "below_threshold"
REJECT_IS_ASSET = "is_own_asset"

#: Candidates scoring below this are recorded and not raised as findings. An
#: unregistered permutation of a brand is not a finding; it is the normal
#: state of 99% of the permutation space.
RAISE_THRESHOLD = 10

#: The most permutations per asset a *manual* scan may ask for.
#:
#: The scheduled path has no such ceiling — it runs on a worker with the
#: configured ``PERMUTATION_CAP`` and nobody is waiting for it. A manual scan
#: runs inline because the operator who pressed the button is waiting for the
#: result, and an absurd cap there does not fail: it holds the request open
#: for minutes, ties up a web worker and ends in a gateway timeout with the
#: scan still running. The bound is small enough that a press returns while
#: somebody is watching, which is the only reason the trigger is useful.
MANUAL_PERMUTATION_CAP = 500

HIGH_RISK_TLDS = {
    "xyz", "top", "icu", "sbs", "cfd", "click", "shop", "store", "site",
    "online", "live", "cc", "tk", "ml", "ga", "cf", "gq", "buzz", "rest",
}


@dataclass(slots=True)
class ScanSummary:
    run: ScanRun
    candidates: int = 0
    raised: int = 0
    updated: int = 0
    rejected: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def reject(self, reason: str) -> None:
        self.rejected[reason] = self.rejected.get(reason, 0) + 1


# ── Entry points ──────────────────────────────────────────────────────────


def run_scan(
    tenant,
    *,
    trigger: str = ScanRun.Trigger.SCHEDULED,
    source: str = DetectionSource.NRD,
    asset_ids: list[str] | None = None,
    triggered_by_id: str | None = None,
    permutation_cap: int | None = None,
) -> ScanSummary:
    """One scan pass for one tenant.

    Scans stop at ``suspended`` and beyond (FR-TEN-05), checked here rather
    than only in the scheduler so a manual trigger cannot bypass it.
    """
    from apps.assets.models import Asset

    if not tenant.is_scanning:
        # A refusal rather than a ValueError: this is reachable from the
        # manual trigger, where an unhandled exception is a 500 with nothing
        # for the screen to say. The scheduler checks the same thing before
        # it gets here, so in that path this is the belt to its braces.
        raise Conflict(
            f"{tenant.name} is {tenant.lifecycle}; scanning is stopped for "
            "this client (FR-TEN-05).",
            message_ar=(
                f"حالة {tenant.name_ar or tenant.name} هي {tenant.lifecycle}؛ "
                "الفحص متوقف لهذا العميل."
            ),
        )

    provider = feed_provider()

    run = ScanRun.objects.create(
        tenant=tenant,
        trigger=trigger,
        source=source,
        status=ScanRun.Status.RUNNING,
        provider=provider.name,
        triggered_by_id=triggered_by_id,
    )
    summary = ScanSummary(run=run)

    assets = Asset.objects.for_tenant(str(tenant.pk)).filter(
        is_active=True,
        asset_type__in=[AssetType.DOMAIN, AssetType.BRAND_TERM, AssetType.EMAIL_DOMAIN],
    )
    if asset_ids:
        assets = assets.filter(pk__in=asset_ids)
    assets = list(assets)

    cap = permutation_cap or settings.PERMUTATION_CAP

    try:
        for asset in assets:
            # Counted on entry, not after the loop. The assignment used to sit
            # below the loop and inside this `try`, so a degraded run skipped
            # it and reported nought assets checked — which reads as "the pass
            # did nothing" next to a candidate count in the hundreds, and is
            # the single most misleading number a partial run can carry. The
            # status is what says the pass was incomplete; this says what it
            # was working through when the feed gave out.
            run.assets_checked += 1
            _scan_asset(tenant, asset, run, summary, cap=cap, provider=provider)
    except AdapterUnavailable as exc:
        # The feed itself went away mid-run. Whatever was raised before that
        # point is real and kept; the run says it was incomplete.
        summary.errors.append(f"{exc.adapter}: {exc.detail or exc}")
        logger.warning("scan degraded: %s", exc, extra={"tenant_id": str(tenant.pk)})

    _finish(run, summary)
    return summary


def _finish(run: ScanRun, summary: ScanSummary) -> None:
    run.finished_at = timezone.now()
    run.candidates_found = summary.candidates
    run.findings_raised = summary.raised
    run.errors = len(summary.errors)
    run.error_summary = "\n".join(summary.errors[:20])

    if summary.errors and summary.raised:
        run.status = ScanRun.Status.PARTIAL
    elif summary.errors and not summary.candidates:
        run.status = ScanRun.Status.FAILED
    elif summary.errors:
        run.status = ScanRun.Status.PARTIAL
    else:
        run.status = ScanRun.Status.SUCCEEDED

    run.save(
        update_fields=[
            "finished_at", "candidates_found", "findings_raised", "errors",
            "error_summary", "status", "assets_checked", "updated_at",
        ]
    )

    from apps.audit.services import record

    record(
        category="scan",
        action="scan.completed",
        action_ar="اكتمال الفحص",
        object_type="scan_run",
        object_id=str(run.pk),
        tenant_id=str(run.tenant_id),
        after=(
            f"{run.status}: {summary.candidates} candidate(s), "
            f"{summary.raised} raised, {summary.updated} updated"
        ),
        detail={"rejected": summary.rejected, "errors": summary.errors[:5]},
    )


def _scan_asset(
    tenant, asset, run: ScanRun, summary: ScanSummary, *, cap: int, provider
) -> None:
    """Generate candidates for one asset and process each."""
    if asset.asset_type == AssetType.BRAND_TERM:
        permutations = generate_for_term(asset.normalised_value, cap=cap)
    else:
        permutations = generate(asset.normalised_value, cap=cap)

    for permutation in permutations:
        try:
            _process_candidate(
                tenant,
                asset,
                run,
                summary,
                value=permutation.value,
                kind=permutation.kind,
                source=CandidateSource.PERMUTATION,
                provider=provider,
            )
        except AdapterUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001
            # One bad candidate must not end a scan of three thousand.
            summary.errors.append(f"{permutation.value}: {exc}")
            logger.exception(
                "candidate processing failed",
                extra={"candidate": permutation.value, "tenant_id": str(tenant.pk)},
            )


# ── Candidate processing ──────────────────────────────────────────────────


def _process_candidate(
    tenant,
    asset,
    run: ScanRun,
    summary: ScanSummary,
    *,
    value: str,
    kind: str,
    source: str,
    provider,
) -> Finding | None:
    """Record, filter, enrich, score and raise one candidate."""
    normalised = normalise(value, AssetType.DOMAIN)
    summary.candidates += 1

    candidate = Candidate.objects.create(
        tenant=tenant,
        scan_run=run,
        asset=asset,
        source=source,
        raw_value=value,
        normalised_value=normalised,
        permutation_kind=kind,
    )

    # ── Cheap rejections, before any network call ──────────────────────────
    from apps.assets.models import Asset as AssetModel

    if AssetModel.objects.for_tenant(str(tenant.pk)).filter(
        normalised_value=normalised
    ).exists():
        return _reject(candidate, summary, REJECT_IS_ASSET, "Monitored asset of this tenant")

    if is_allowlisted(str(tenant.pk), normalised):
        return _reject(candidate, summary, REJECT_ALLOWLISTED, "Matches an allowlist entry")

    from apps.cases.services import identity_key

    identity = identity_key(asset_type="domain", normalised_identifier=normalised)

    verdict = check_suppressed(str(tenant.pk), identity)
    if verdict.suppressed:
        return _reject(candidate, summary, REJECT_SUPPRESSED, verdict.reason[:255])

    # ── Enrichment, cheapest first ────────────────────────────────────────
    rdap = provider.lookup_rdap(normalised)
    if not rdap.registered:
        return _reject(candidate, summary, REJECT_UNREGISTERED, "Not registered")

    dns = provider.resolve_dns(normalised)
    tls = provider.inspect_tls(normalised) if dns.resolves else None
    network = provider.lookup_network(dns.a_records[0]) if dns.a_records else None

    # ── Capture, only for something that resolves ─────────────────────────
    capture = None
    if dns.resolves:
        capture = _capture(tenant, normalised, summary)

    reputation = (
        provider.check_reputation(f"https://{normalised}/") if dns.resolves else None
    )

    hosting_state = _hosting_state(dns, capture)
    observation = _observe(
        tenant=tenant,
        asset=asset,
        normalised=normalised,
        permutation_kind=kind,
        rdap=rdap,
        dns=dns,
        tls=tls,
        network=network,
        capture=capture,
        reputation=reputation,
        hosting_state=hosting_state,
    )

    from apps.scoring.engine import evaluate

    provisional = evaluate(observation)
    if provisional.score < RAISE_THRESHOLD:
        return _reject(
            candidate,
            summary,
            REJECT_BELOW_THRESHOLD,
            f"Scored {provisional.score}, below the raise threshold of {RAISE_THRESHOLD}",
        )

    return _raise_finding(
        tenant=tenant,
        asset=asset,
        run=run,
        candidate=candidate,
        summary=summary,
        normalised=normalised,
        identity=identity,
        observation=observation,
        rdap=rdap,
        dns=dns,
        tls=tls,
        network=network,
        capture=capture,
        reputation=reputation,
        hosting_state=hosting_state,
    )


def _reject(candidate: Candidate, summary: ScanSummary, reason: str, detail: str) -> None:
    candidate.rejected_reason = reason
    candidate.rejected_detail = detail[:255]
    candidate.save(update_fields=["rejected_reason", "rejected_detail", "updated_at"])
    summary.reject(reason)
    return


def _capture(tenant, host: str, summary: ScanSummary):  # type: ignore[no-untyped-def]
    """Capture a page, tolerating an unavailable capture service.

    A missing capture degrades the score (no visual factors fire) but must not
    stop a finding being raised: a live look-alike with a recent registration
    and an MX record is worth raising on registration data alone.
    """
    from apps.assets.models import Asset as AssetModel
    from apps.assets.services import reference_logins

    references = tuple(
        ref.phash for ref in reference_logins(str(tenant.pk)) if ref.phash
    )
    # The tenant's own hostnames, so a look-alike that merely forwards to the
    # real site can be recognised as `redirects_to_legitimate` (FR-DOM-09)
    # rather than scored as live content. Read here rather than in the
    # adapter: this query runs inside the tenant's row-level security context
    # and an adapter has none.
    legitimate = tuple(
        AssetModel.objects.for_tenant(str(tenant.pk))
        .filter(is_active=True, asset_type__in=[AssetType.DOMAIN, AssetType.EMAIL_DOMAIN])
        .values_list("normalised_value", flat=True)
    )

    try:
        return capture_provider().capture(
            f"https://{host}/",
            tenant_id=str(tenant.pk),
            reference_phashes=references,
            legitimate_hosts=legitimate,
        )
    except AdapterUnavailable as exc:
        summary.errors.append(f"capture unavailable for {host}: {exc}")
        return None


def _hosting_state(dns, capture) -> str:  # type: ignore[no-untyped-def]
    """FR-DOM-09 classification."""
    if not dns.resolves:
        return HostingState.REGISTERED_NO_DNS
    if capture is None or not capture.succeeded:
        return HostingState.REGISTERED_NO_DNS
    if capture.redirects_to_legitimate:
        return HostingState.REDIRECTS_TO_LEGITIMATE
    if capture.has_login_form:
        return HostingState.LIVE_LOGIN_FORM
    if capture.looks_parked:
        return HostingState.PARKED
    return HostingState.LIVE_CONTENT


def _carries_brand_term(brand_label: str, candidate_label: str) -> bool:
    """Whether a candidate's label carries the brand term (FR-SCORE, +10).

    Two things this has to get right, and it used to get both wrong.

    **An exact match counts.** This read ``brand_label in candidate_label and
    brand_label != candidate_label``, which excluded the single most obvious
    impersonation shape there is: the brand name verbatim on another TLD.
    ``stcpay.org`` against an asset of ``stcpay.com`` scored *nothing* from the
    one identifier rule that should plainly fire, and a parked ``.org`` then
    landed below the raise threshold and was never seen by anybody. The
    exclusion was guarding against a tenant's own asset scoring against
    itself, but that case never reaches here: ``generate`` never emits the
    asset it was given, and ``_process_candidate`` rejects any candidate
    matching a monitored asset of the tenant as ``is_own_asset`` before a
    single network call.

    **Separators are not part of the term.** A plain substring test reads
    ``stc-pay`` as unrelated to ``stcpay``, because of one hyphen. Splitting a
    brand with a separator is a deliberate evasion, not a different name, so
    both sides are reduced to their alphanumerics before comparing. That adds
    no class of false positive: anything matching after the reduction either
    matched before it or differs from the brand only by characters a reader
    does not see.
    """
    brand = _alphanumerics(brand_label)
    return bool(brand) and brand in _alphanumerics(candidate_label)


def _alphanumerics(value: str) -> str:
    """A label with its separators removed, for comparing one to another."""
    return "".join(character for character in value if character.isalnum())


def _observe(
    *,
    tenant,
    asset,
    normalised: str,
    permutation_kind: str,
    rdap,
    dns,
    tls,
    network,
    capture,
    reputation,
    hosting_state: str,
) -> Observation:
    """Assemble everything the rule engine needs, in one flat record."""
    from apps.assets.services import reference_logins

    now = timezone.now()
    suffix = normalised.rsplit(".", 1)[-1] if "." in normalised else ""

    phash_distance = None
    if capture is not None and capture.phash:
        distances = [
            hamming_distance(capture.phash, ref.phash)
            for ref in reference_logins(str(tenant.pk))
            if ref.phash
        ]
        phash_distance = min(distances) if distances else None

    brand_label = asset.normalised_value.split(".")[0]
    candidate_label = normalised.split(".")[0]

    return Observation(
        abuse_type=_abuse_type(permutation_kind, hosting_state, capture),
        hosting_state=hosting_state,
        registered=rdap.registered,
        registration_age_days=(
            (now - rdap.registered_at).days if rdap.registered_at else None
        ),
        registrant_redacted=rdap.registrant_redacted,
        has_mx=bool(dns.mx_records),
        has_certificate=bool(tls and tls.has_certificate),
        certificate_age_days=(
            (now - tls.not_before).days if tls and tls.not_before else None
        ),
        high_risk_tld=suffix in HIGH_RISK_TLDS,
        country=rdap.country or (network.country if network else ""),
        resolves=dns.resolves,
        has_login_form=bool(capture and capture.has_login_form),
        has_password_field=bool(capture and capture.has_password_field),
        looks_parked=bool(capture and capture.looks_parked),
        redirects_to_legitimate=bool(capture and capture.redirects_to_legitimate),
        status_code=capture.status_code if capture else None,
        phash_distance=phash_distance,
        dom_matches_reference=bool(capture and capture.has_login_form and phash_distance
                                   is not None and phash_distance <= 12),
        favicon_matches_reference=False,
        title_contains_brand=bool(
            capture and brand_label and brand_label in (capture.title or "").lower()
        ),
        confusable=is_confusable(normalised),
        homoglyph=permutation_kind == "homoglyph",
        brand_term_in_label=_carries_brand_term(brand_label, candidate_label),
        reputation_verdict=reputation.verdict if reputation else "unknown",
        reputation_detections=reputation.detections if reputation else 0,
        asset_severity_floor=asset.severity_floor,
    )


def _abuse_type(permutation_kind: str, hosting_state: str, capture) -> str:  # type: ignore[no-untyped-def]
    """Classify what kind of abuse this looks like.

    The hosting state dominates the permutation class: a homoglyph domain
    serving a cloned login page is a cloned login first and a homoglyph
    second, and the abuse type is what drives playbook selection.
    """
    if hosting_state == HostingState.LIVE_LOGIN_FORM:
        return AbuseType.CLONED_LOGIN
    if hosting_state == HostingState.PARKED:
        return AbuseType.PARKED
    if permutation_kind == "homoglyph":
        return AbuseType.HOMOGLYPH
    if permutation_kind == "combosquat":
        return AbuseType.COMBOSQUAT
    if permutation_kind in {"replacement", "omission", "transposition", "insertion",
                            "repetition", "vowel_swap", "pluralisation", "bitsquat"}:
        return AbuseType.TYPOSQUAT
    return AbuseType.TYPOSQUAT


@transaction.atomic
def _raise_finding(
    *,
    tenant,
    asset,
    run: ScanRun,
    candidate: Candidate,
    summary: ScanSummary,
    normalised: str,
    identity: str,
    observation: Observation,
    rdap,
    dns,
    tls,
    network,
    capture,
    reputation,
    hosting_state: str,
) -> Finding:
    """Create the finding, its case, its evidence and its score."""
    from apps.assets.services import to_unicode
    from apps.cases.services import open_or_update_case
    from apps.evidence.services import store_capture
    from apps.scoring.engine import evaluate

    provisional = evaluate(observation)

    fingerprint = suppression_fingerprint(
        hosting_state=hosting_state,
        has_login_form=observation.has_login_form,
        ip=dns.a_records[0] if dns.a_records else "",
        cert_issuer=tls.issuer if tls else "",
    )

    outcome = open_or_update_case(
        tenant=tenant,
        identity=identity,
        identifier=to_unicode(normalised),
        punycode=normalised if normalised != to_unicode(normalised) else "",
        confusable=observation.confusable,
        severity=provisional.severity,
        abuse_type=observation.abuse_type,
        hosting_state=hosting_state,
        source=run.source,
        score=provisional.score,
        score_max=provisional.score_max,
    )
    case = outcome.case

    finding = Finding.objects.create(
        tenant=tenant,
        case=case,
        candidate=candidate,
        scan_run=run,
        asset=asset,
        identity_key=identity,
        identifier=to_unicode(normalised),
        punycode=normalised if normalised != to_unicode(normalised) else "",
        confusable=observation.confusable,
        severity=provisional.severity,
        abuse_type=observation.abuse_type,
        hosting_state=hosting_state,
        source=run.source,
        score=provisional.score,
        score_max=provisional.score_max,
        registrar=rdap.registrar,
        registrant=rdap.registrant,
        registered_at=rdap.registered_at,
        ip=dns.a_records[0] if dns.a_records else "",
        asn=network.asn if network else "",
        country=observation.country,
        has_mx=bool(dns.mx_records),
        cert_issuer=tls.issuer if tls else "",
        cert_first_seen=tls.first_seen_at if tls else None,
        final_url=capture.final_url if capture else "",
        phash_score=(
            1.0 - (observation.phash_distance / 64)
            if observation.phash_distance is not None
            else None
        ),
        visual_reference="brand login reference" if observation.phash_distance is not None else "",
        fingerprint=fingerprint,
        enrichment={
            "nameservers": list(rdap.nameservers),
            "redirectChain": list(capture.redirect_chain) if capture else [],
            "reputation": {
                "verdict": reputation.verdict if reputation else "unknown",
                "detections": reputation.detections if reputation else 0,
            },
            "capture": {
                "title": capture.title if capture else "",
                "statusCode": capture.status_code if capture else None,
                "formFields": list(capture.form_field_names) if capture else [],
                "synthetic": bool(capture and capture.synthetic),
            },
            "permutationKind": candidate.permutation_kind,
        },
    )

    # Score is applied against the stored finding so the factors persist and
    # explain this particular score (FR-SCORE-02).
    apply_score(finding, observation)

    if capture is not None:
        store_capture(case=case, result=capture, finding=finding)

    case.score = finding.score
    case.score_max = finding.score_max
    case.save(update_fields=["score", "score_max", "updated_at"])

    if outcome.created:
        summary.raised += 1
    else:
        summary.updated += 1

    _link_shared_infrastructure(case, finding)
    _maybe_enrich_with_agent(case, finding)

    return finding


def _link_shared_infrastructure(case, finding: Finding) -> None:
    """FR-CASE-06 — link cases that share infrastructure.

    Only the attributes that actually indicate a common operator: a shared
    nameserver set or a shared address. A shared registrar links almost
    nothing, because half the look-alike domains in the world are registered
    at the same three registrars.
    """
    from apps.cases.services import link_cases
    from apps.common.enums import OPEN_STATES

    nameservers = finding.enrichment.get("nameservers") or []

    candidates = (
        Finding.objects.for_tenant(str(finding.tenant_id))
        .filter(case__state__in=OPEN_STATES)
        .exclude(case_id=case.pk)
        .select_related("case")
    )

    for other in candidates[:200]:
        if finding.ip and other.ip == finding.ip:
            link_cases(
                case, other.case, attribute="ip", attribute_ar="عنوان IP",
                shared_value=finding.ip, confidence=0.75,
            )
            continue
        other_ns = set(other.enrichment.get("nameservers") or [])
        if nameservers and other_ns and set(nameservers) == other_ns:
            link_cases(
                case, other.case, attribute="nameserver", attribute_ar="خادم أسماء",
                shared_value=",".join(sorted(nameservers)[:2]), confidence=0.6,
            )


def _maybe_enrich_with_agent(case, finding: Finding) -> None:
    """Request triage agent enrichment, for high and critical only.

    Architecture §7.5: agents run only on high and critical findings; the rule
    engine handles the long tail at zero marginal cost. An unavailable gateway
    flags the finding and changes nothing else (FR-AI-10).
    """
    from apps.agents.services import run_triage

    floor = SEVERITY_RANK.get(settings.AGENT_MIN_SEVERITY, 1)
    if SEVERITY_RANK.get(finding.severity, 99) > floor:
        return

    try:
        run_triage(case=case, finding=finding)
    except AdapterUnavailable:
        finding.agent_enrichment_missing = True
        finding.save(update_fields=["agent_enrichment_missing", "updated_at"])
        case.agent_enrichment_missing = True
        case.save(update_fields=["agent_enrichment_missing", "updated_at"])


# ── Feed ingestion (FR-DOM-04, FR-DOM-05) ─────────────────────────────────


def ingest_feed(feed: str, *, limit: int = 500) -> dict[str, Any]:
    """Read a global feed once and match it against every tenant's assets.

    Read once, not per tenant: the stream is identical for everybody, and
    reading it per tenant would multiply external request volume by the
    tenant count and breach the free-tier limits A-17 depends on.

    The cursor is advanced only on a clean read. A partial read leaves it
    where it was, so rate-limited work is deferred rather than skipped
    (FR-SCH-06).
    """
    from apps.assets.models import Asset
    from apps.common.context import cross_tenant_read, tenant_context
    from apps.tenancy.models import Tenant

    provider = feed_provider()
    cursor_row, _ = FeedCursor.objects.get_or_create(feed=feed)
    cursor_row.last_run_at = timezone.now()

    fetchers = {
        "ct": provider.fetch_certificate_transparency,
        "nrd": provider.fetch_newly_registered_domains,
    }
    fetch = fetchers.get(feed)
    if fetch is None:
        raise ValueError(f"Unknown feed {feed!r}")

    try:
        batch = fetch(cursor=cursor_row.position, limit=limit)
    except AdapterUnavailable as exc:
        cursor_row.consecutive_failures += 1
        cursor_row.last_error = str(exc)
        cursor_row.save(
            update_fields=["last_run_at", "consecutive_failures", "last_error"]
        )
        return {"feed": feed, "status": "unavailable", "matched": 0, "error": str(exc)}

    # Match every record against every tenant's active assets. At ten tenants
    # with a few hundred assets this is a small in-memory join; at a hundred
    # it becomes a trigram query against the database (ADR-003, T-03).
    with cross_tenant_read(f"feed matching: {feed}"):
        assets = list(
            Asset.objects.filter(
                is_active=True,
                asset_type__in=[AssetType.DOMAIN, AssetType.BRAND_TERM],
            ).select_related("tenant")
        )

    matched = 0
    by_tenant: dict[str, list[tuple[Any, Any]]] = {}

    for record in batch.records:
        normalised = normalise(record.value, AssetType.DOMAIN)
        for asset in assets:
            brand = asset.normalised_value.split(".")[0]
            if len(brand) >= 4 and brand in normalised:
                by_tenant.setdefault(str(asset.tenant_id), []).append((asset, record))
                matched += 1
                break

    raised = 0
    for tenant_id, pairs in by_tenant.items():
        tenant = Tenant.objects.filter(pk=tenant_id).first()
        if tenant is None or not tenant.is_scanning:
            continue

        with tenant_context(tenant_id):
            run = ScanRun.objects.create(
                tenant=tenant,
                trigger=ScanRun.Trigger.SCHEDULED,
                source=DetectionSource.CT if feed == "ct" else DetectionSource.NRD,
                status=ScanRun.Status.RUNNING,
                provider=provider.name,
            )
            summary = ScanSummary(run=run)

            for asset, record in pairs:
                try:
                    _process_candidate(
                        tenant, asset, run, summary,
                        value=record.value,
                        kind="feed",
                        source=CandidateSource.CT if feed == "ct" else CandidateSource.NRD,
                        provider=provider,
                    )
                except Exception as exc:  # noqa: BLE001
                    summary.errors.append(f"{record.value}: {exc}")

            run.assets_checked = len({a.pk for a, _ in pairs})
            _finish(run, summary)
            raised += summary.raised

    if not batch.partial:
        cursor_row.position = batch.next_cursor
        cursor_row.last_success_at = timezone.now()
        cursor_row.consecutive_failures = 0
        cursor_row.last_error = ""
    cursor_row.records_seen += len(batch.records)
    cursor_row.save()

    return {
        "feed": feed,
        "status": "partial" if batch.partial else "ok",
        "records": len(batch.records),
        "matched": matched,
        "raised": raised,
        "cursor": cursor_row.position,
    }


# ── EASM discovery (FR-EASM, D-16 passive only) ───────────────────────────


def discover_assets(tenant) -> dict[str, Any]:
    """Passive subdomain discovery for one tenant.

    Nothing is probed. Certificate transparency and passive DNS are read;
    no port scanning and no vulnerability testing (D-16, FR-DOM-13).
    """
    from apps.assets.models import Asset
    from apps.assets.services import record_discovered

    provider = feed_provider()
    apexes = [
        a.normalised_value
        for a in Asset.objects.for_tenant(str(tenant.pk)).filter(
            asset_type=AssetType.DOMAIN, is_active=True
        )
    ]

    discovered = 0
    new = 0

    for apex in apexes:
        try:
            batch = provider.discover_subdomains(apex)
        except (AdapterUnavailable, NotImplementedError):
            continue

        for record in batch.records:
            _, created = record_discovered(
                tenant,
                host=record.value,
                source="ct" if record.source == "ct" else "passive_dns",
                cert_issuer=str(record.metadata.get("issuer", "")),
            )
            discovered += 1
            new += int(created)

    from apps.audit.services import record as audit

    audit(
        category="scan",
        action="easm.discovery_completed",
        action_ar="اكتمال اكتشاف الأصول",
        object_type="tenant",
        object_id=str(tenant.pk),
        tenant_id=str(tenant.pk),
        after=f"{discovered} host(s) seen, {new} new",
    )

    return {"apexes": len(apexes), "discovered": discovered, "new": new}


# ── Re-capture (FR-CAP-07) ────────────────────────────────────────────────


def recapture_open_cases(tenant, *, max_cases: int = 50) -> dict[str, Any]:
    """Re-capture open cases, keeping only materially changed captures.

    FR-CAP-07: every 6 hours for 7 days, then daily. A new capture is retained
    only when the perceptual hash differs beyond a threshold, on the first
    capture, or on a state change — which is what keeps evidence storage from
    growing without bound (it is the dominant storage driver, Architecture
    §4.2).
    """
    from apps.cases.models import Case
    from apps.common.enums import OPEN_STATES
    from apps.evidence.services import store_capture

    now = timezone.now()
    cases = list(
        Case.objects.for_tenant(str(tenant.pk))
        .filter(state__in=OPEN_STATES)
        .order_by("-severity", "-last_seen")[:max_cases]
    )

    recaptured = 0
    retained = 0

    for case in cases:
        age = (now - case.first_detected).days
        interval = timedelta(hours=6) if age <= 7 else timedelta(days=1)

        latest = case.evidence_objects.filter(
            kind="screenshot_full"
        ).order_by("-captured_at").first()
        if latest and now - latest.captured_at < interval:
            continue

        result = _capture(tenant, case.punycode or case.identifier, ScanSummary(run=None))  # type: ignore[arg-type]
        if result is None:
            continue
        recaptured += 1

        finding = case.latest_finding
        previous_phash = (
            finding.enrichment.get("capture", {}).get("phash") if finding else None
        )
        distance = (
            hamming_distance(result.phash, previous_phash) if previous_phash else 64
        )

        # First capture, a material visual change, or a hosting-state change.
        if latest is None or distance > 6:
            store_capture(case=case, result=result, finding=finding)
            retained += 1

    # A scan leaves a ``scan.completed`` record behind it; this left nothing,
    # which made the one collection act an operator can trigger by hand the
    # one with no account of itself. It touches evidence on open cases, so it
    # is exactly the kind of thing somebody asks about later.
    from apps.audit.services import record

    record(
        category="scan",
        action="capture.refreshed",
        action_ar="تحديث الالتقاط",
        object_type="tenant",
        object_id=str(tenant.pk),
        tenant_id=str(tenant.pk),
        after=(
            f"{len(cases)} open case(s) considered, {recaptured} re-captured, "
            f"{retained} retained"
        ),
        detail={"considered": len(cases), "recaptured": recaptured, "retained": retained},
    )

    return {"considered": len(cases), "recaptured": recaptured, "retained": retained}


def content_fingerprint(*parts: str) -> str:
    """A stable fingerprint over page content, for campaign grouping."""
    return sha256_hex("\x1f".join(parts))
