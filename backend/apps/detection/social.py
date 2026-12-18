"""The social, app-store and marketplace scan (FR-SOC-01 … 08).

The counterpart of :func:`apps.detection.services.run_scan`, sharing its
``ScanRun``, its per-tenant lock, its ``Candidate`` funnel with reasons and its
``_finish`` accounting — because an operator reading the operations screen
should not have to learn a second vocabulary for the same kind of work. What
differs is everything underneath, and the differences are forced:

**Two ways of finding candidates, not one.** The domain scan generates and then
asks. Here, some platforms can be *searched* by brand name (YouTube, the App
Store, and through a scoped web search the rest) and some can only be *asked
about one handle at a time* (Instagram's business discovery, X's user lookup).
So the pass does both: it searches where it can, and it probes generated handles
where it cannot. A platform that supports neither contributes nothing and says
so, rather than reporting that it found nothing.

**Rejection happens before the expensive half, and the expensive half is
different.** A domain candidate costs one RDAP lookup against a registry that
allows sixty a minute. A handle costs a call against a free tier that may allow
a hundred a *day*, so the tenant's own accounts, the allowlist and the
suppression list are all checked before anything is asked of a platform — and
the name-similarity filter is checked before the capture, which is the single
most expensive step.

**The similarity filter is load-bearing rather than cosmetic.** Apple's search
for "STC Pay" returns WhatsApp, Snapchat and TikTok, because app-store relevance
matching is loose. Without a name filter the first social scan a client ever
sees would raise a case against WhatsApp, and nothing else about the product
would matter after that.

**A profile has none of the signals a domain has.** No registrar, no
certificate, no DOM to compare, no nameservers. The scoring rules that carry a
domain finding score nothing here, which is why FR-SOC-07's own factors exist
and why they are weighted higher: without them every social finding would sit
below the raise threshold and the channel would look quiet.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from adapters.base import AdapterUnavailable, capture_provider, social_provider
from adapters.social.base import ProfileRecord
from apps.common.enums import (
    PLAYBOOK_KIND_FOR_PLATFORM,
    SOCIAL_PLATFORMS,
    AbuseType,
    AssetType,
    CandidateSource,
    DetectionSource,
    EvidenceKind,
    HostingState,
    Milestone,
    Platform,
)
from apps.common.errors import Conflict
from apps.scoring.engine import Observation

from . import handles as H
from .models import Candidate, Finding, ScanRun

logger = logging.getLogger(__name__)

#: Asset types a social pass sweeps. The mirror image of ``run_scan``'s filter,
#: which takes domains, brand terms and email domains — and the reason a brand
#: term appears in both: it is the only asset that produces candidates on every
#: channel, and the one a client is most likely to have.
SCANNED_TYPES = (
    AssetType.BRAND_TERM,
    AssetType.SOCIAL_HANDLE,
    AssetType.EXECUTIVE,
    AssetType.APP_IDENTIFIER,
)

#: Rejection reasons, matching the vocabulary ``run_scan`` already records so
#: the two passes can be read in one table.
REJECT_IS_ASSET = "is_own_asset"
REJECT_ALLOWLISTED = "allowlisted"
REJECT_SUPPRESSED = "suppressed"
REJECT_NO_SUCH_ACCOUNT = "no_such_account"
REJECT_NAME_TOO_DIFFERENT = "name_too_different"
REJECT_BELOW_THRESHOLD = "below_threshold"
REJECT_UNANSWERED = "unanswered"

#: Below this, two names are simply different. Set against observed app-store
#: noise rather than chosen for roundness: "STC Bank" against the term "stcpay"
#: scores about 0.63 and is a different company, where "stcpay ksa" scores 0.75
#: and is not.
NAME_FLOOR = 0.70

#: Bio and description phrasings that assert officialdom (FR-SOC-07). Matched
#: case-insensitively against a normalised bio. Deliberately narrow: "official"
#: alone appears in plenty of legitimate bios, so the phrase has to claim
#: *identity*, not merely contain the word.
OFFICIAL_CLAIMS: tuple[str, ...] = (
    "official account", "official page", "official channel", "officially",
    "verified account", "the only official", "sole official",
    "الحساب الرسمي", "الصفحة الرسمية", "القناة الرسمية",
)

#: Phrasings that solicit money or a private channel in which to ask for it.
#: The pattern that turns an impersonation into a fraud.
PAYMENT_SOLICITATIONS: tuple[str, ...] = (
    "send payment", "transfer to", "pay here", "payment link", "wallet address",
    "dm for", "dm to claim", "whatsapp us", "contact us on whatsapp",
    "click the link", "claim your", "winner", "prize", "refund",
    "تحويل", "ادفع", "رابط الدفع", "تواصل معنا واتساب", "جائزة",
)

#: Profiles score on fewer signals than domains, so the bar is lower. A domain
#: at 10 has at least a registration date and a DNS answer behind it; a profile
#: at 10 has a name and a platform, which is enough to put in front of an
#: analyst but not enough to act on alone.
RAISE_THRESHOLD = 10

#: Handles per brand term per platform for a scan triggered by hand.
#:
#: Lower than the domain scan's 500 for a different reason. That ceiling exists
#: because the pass runs inline while somebody waits, and 500 RDAP lookups is
#: eight minutes. This one exists because the budget is a *daily* quota: a
#: YouTube key allows a hundred searches a day and Google Programmable Search a
#: hundred queries, so an operator pressing the button four times in an
#: afternoon must not be able to exhaust tomorrow's monitoring as well.
MANUAL_HANDLE_CAP = 60


@dataclass(slots=True)
class SocialSummary:
    """What one social pass did. Mirrors ``ScanSummary``."""

    run: ScanRun
    candidates: int = 0
    raised: int = 0
    updated: int = 0
    rejected: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    #: Per-source note from the provider, so "YouTube's quota was spent at
    #: eleven" is readable rather than inferable.
    notes: dict[str, str] = field(default_factory=dict)
    #: True when any source could not be read. The run is recorded `partial`.
    partial: bool = False

    def reject(self, reason: str) -> None:
        self.rejected[reason] = self.rejected.get(reason, 0) + 1


# ── Entry point ───────────────────────────────────────────────────────────


def run_social_scan(
    tenant,
    *,
    trigger: str = ScanRun.Trigger.SCHEDULED,
    asset_ids: list[str] | None = None,
    handle_cap: int | None = None,
    platforms: tuple[str, ...] = (),
    triggered_by_id: str | None = None,
) -> SocialSummary:
    """One social pass for one tenant.

    Stops at ``suspended`` and beyond for the same reason ``run_scan`` does
    (FR-TEN-05), checked here rather than only in the scheduler so a manual
    trigger cannot route around it.
    """
    from apps.assets.models import Asset

    if not tenant.is_scanning:
        raise Conflict(
            f"{tenant.name} is {tenant.lifecycle}, so it is not scanned.",
            message_ar="هذا العميل غير خاضع للفحص حالياً.",
        )

    provider = social_provider()
    run = ScanRun.objects.create(
        tenant=tenant,
        trigger=trigger,
        source=DetectionSource.SOCIAL,
        status=ScanRun.Status.RUNNING,
        provider=provider.name,
        triggered_by_id=triggered_by_id,
        started_at=timezone.now(),
    )
    summary = SocialSummary(run=run)

    assets = Asset.objects.for_tenant(str(tenant.pk)).filter(
        is_active=True, asset_type__in=SCANNED_TYPES
    )
    if asset_ids:
        assets = assets.filter(pk__in=asset_ids)
    assets = list(assets)

    run.assets_checked = len(assets)
    run.save(update_fields=["assets_checked", "updated_at"])

    cap = handle_cap or settings.HANDLE_CAP
    wanted = platforms or _covered_platforms(provider)

    for asset in assets:
        try:
            _scan_asset(
                tenant, asset, run, summary,
                provider=provider, cap=cap, platforms=wanted,
            )
        except Exception as exc:  # noqa: BLE001 - one asset must not end the pass
            summary.errors.append(f"{asset.normalised_value}: {exc}")
            logger.exception(
                "social asset scan failed",
                extra={"asset": asset.normalised_value, "tenant_id": str(tenant.pk)},
            )

    _finish(run, summary)
    return summary


def _covered_platforms(provider) -> tuple[str, ...]:  # type: ignore[no-untyped-def]
    """The platforms this deployment can actually reach, per FR-SOC-08.

    Asked rather than assumed. A pass over a platform with no credential would
    spend its whole budget raising ``AdapterUnavailable`` once per candidate,
    and record a scan that touched nothing as one that found nothing.
    """
    try:
        matrix = provider.capabilities()
    except NotImplementedError:
        return tuple(Platform.values)
    return tuple(p for p, entry in matrix.items() if entry.get("covered"))


def _finish(run: ScanRun, summary: SocialSummary) -> None:
    run.finished_at = timezone.now()
    run.candidates_found = summary.candidates
    run.findings_raised = summary.raised
    run.errors = len(summary.errors)
    run.error_summary = "\n".join(summary.errors[:20])

    # `partial` is also set when a source was unreadable even with no errors
    # raised: a pass that searched two platforms of six succeeded at what it
    # attempted and must not be recorded as a complete look.
    if summary.errors and not summary.candidates:
        run.status = ScanRun.Status.FAILED
    elif summary.errors or summary.partial:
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
            f"{run.status}: social, {summary.candidates} candidate(s), "
            f"{summary.raised} raised, {summary.updated} updated"
        ),
        detail={
            "rejected": summary.rejected,
            "sources": summary.notes,
            "errors": summary.errors[:5],
        },
    )


# ── One asset ─────────────────────────────────────────────────────────────


def _scan_asset(
    tenant, asset, run: ScanRun, summary: SocialSummary, *, provider, cap: int,
    platforms: tuple[str, ...],
) -> None:
    """Search for, and probe for, impersonations of one asset."""
    term = _term_for(asset)
    if not term:
        return

    # Searching first is not an arbitrary order. A search returns accounts that
    # genuinely exist, with follower counts and creation dates attached; a probe
    # confirms a guess and returns almost nothing. Where both would find the
    # same account, the search's record is the one worth keeping.
    for record in _search(term, summary, provider=provider, platforms=platforms):
        _process(tenant, asset, run, summary, record=record, term=term,
                 source=CandidateSource.SOCIAL if record.discovered_via == "search"
                 else CandidateSource.WEBSEARCH)

    for record in _probe(term, summary, provider=provider, platforms=platforms, cap=cap):
        _process(tenant, asset, run, summary, record=record, term=term,
                 source=CandidateSource.HANDLE)


def _term_for(asset) -> str:  # type: ignore[no-untyped-def]
    """The name to look for, per asset type.

    An executive asset searches for a person and a brand term for a company, but
    both reduce to "a name somebody might impersonate", so one function serves
    both rather than two code paths that drift.
    """
    value = (asset.normalised_value or asset.label or "").strip()
    if asset.asset_type == AssetType.APP_IDENTIFIER:
        # A bundle id is not a searchable name. The label is, and it is what the
        # client typed.
        return (asset.label or value).strip()
    return value


def _search(
    term: str, summary: SocialSummary, *, provider, platforms: tuple[str, ...]
) -> list[ProfileRecord]:
    try:
        batch = provider.search_profiles(term, platforms=platforms, limit=25)
    except AdapterUnavailable as exc:
        summary.notes["search"] = exc.detail or str(exc)
        summary.partial = True
        return []

    summary.notes.update(batch.notes)
    summary.partial = summary.partial or batch.partial
    return list(batch.records)


def _probe(
    term: str, summary: SocialSummary, *, provider, platforms: tuple[str, ...], cap: int
) -> list[ProfileRecord]:
    """Generated handles, confirmed one at a time, on platforms that allow it.

    Only platforms with a handle syntax and a public profile URL — an app
    identifier is not generated from a name, so the stores are reached by
    searching their own catalogues instead.
    """
    found: list[ProfileRecord] = []
    for platform in platforms:
        if platform not in H.PROBEABLE:
            continue
        candidates = H.generate(term, cap=cap, platform=platform)
        for candidate in candidates:
            try:
                record = provider.lookup_profile(platform, candidate.value)
            except AdapterUnavailable as exc:
                # The whole platform is unavailable, not this one handle: stop
                # asking it rather than raising the same refusal per candidate
                # and burning the budget on nothing.
                summary.notes[platform] = exc.detail or str(exc)
                summary.partial = True
                break
            if record is None:
                summary.reject(REJECT_NO_SUCH_ACCOUNT)
                summary.candidates += 1
                continue
            found.append(record)
    return found


# ── One candidate ─────────────────────────────────────────────────────────


def _process(
    tenant, asset, run: ScanRun, summary: SocialSummary, *,
    record: ProfileRecord, term: str, source: str,
) -> Finding | None:
    """Record, filter, score and raise one profile."""
    from apps.assets.services import is_allowlisted
    from apps.cases.services import identity_key

    handle = H.normalise(record.handle)
    if not handle or not record.platform:
        return None

    summary.candidates += 1
    candidate = Candidate.objects.create(
        tenant=tenant,
        scan_run=run,
        asset=asset,
        source=source,
        raw_value=record.profile_url or handle,
        normalised_value=handle[:255],
        permutation_kind=record.discovered_via[:40],
    )

    # ── Cheap rejections, before the capture ──────────────────────────────
    if _is_own_account(tenant, record.platform, handle):
        return _reject(
            candidate, summary, REJECT_IS_ASSET,
            "An official account of this tenant",
        )

    if is_allowlisted(str(tenant.pk), handle) or is_allowlisted(
        str(tenant.pk), f"{record.platform}:{handle}"
    ):
        return _reject(candidate, summary, REJECT_ALLOWLISTED, "Matches an allowlist entry")

    identity = identity_key(
        asset_type=_asset_type_for(record.platform),
        normalised_identifier=handle,
        platform=record.platform,
    )

    from apps.assets.services import check_suppressed

    verdict = check_suppressed(str(tenant.pk), identity)
    if verdict.suppressed:
        return _reject(candidate, summary, REJECT_SUPPRESSED, verdict.reason[:255])

    # ── The name filter, before anything expensive ────────────────────────
    # Apple's relevance matching returns WhatsApp for "STC Pay". Without this,
    # the first social scan a client sees raises a case against WhatsApp.
    name_score = max(
        H.similarity(record.display_name, term),
        H.similarity(handle, term),
    )
    if name_score < NAME_FLOOR and not H.contains_brand(record.display_name, term):
        return _reject(
            candidate, summary, REJECT_NAME_TOO_DIFFERENT,
            f"Name similarity {name_score:.2f} is below {NAME_FLOOR:.2f}",
        )

    capture = _capture_profile(tenant, record, summary)
    observation = _observe(record, term=term, name_score=name_score, asset=asset)

    from apps.scoring.engine import evaluate

    provisional = evaluate(observation)
    if provisional.score < RAISE_THRESHOLD:
        return _reject(
            candidate, summary, REJECT_BELOW_THRESHOLD,
            f"Scored {provisional.score}, below the raise threshold of {RAISE_THRESHOLD}",
        )

    return _raise_finding(
        tenant=tenant, asset=asset, run=run, candidate=candidate, summary=summary,
        record=record, handle=handle, identity=identity, observation=observation,
        provisional=provisional, capture=capture,
    )


def _reject(candidate: Candidate, summary: SocialSummary, reason: str, detail: str) -> None:
    candidate.rejected_reason = reason
    candidate.rejected_detail = detail[:255]
    candidate.save(update_fields=["rejected_reason", "rejected_detail", "updated_at"])
    summary.reject(reason)
    return


def _asset_type_for(platform: str) -> str:
    """Which asset type an identity on this platform belongs to."""
    if platform in {Platform.APP_STORE, Platform.GOOGLE_PLAY}:
        return AssetType.APP_IDENTIFIER
    return AssetType.SOCIAL_HANDLE


def _is_own_account(tenant, platform: str, handle: str) -> bool:
    """Whether this is an account the tenant has told us is theirs (FR-SOC-05).

    Two places to look, and both matter. An ``Asset`` of type
    ``social_handle`` is the client saying "this account is ours"; an
    ``Executive.official_handles`` entry is them saying "this account is our
    chief executive's". Until now nothing read the second, so an executive's
    real LinkedIn would have been raised as an impersonation of themselves.
    """
    from apps.assets.models import Asset, Executive

    if (
        Asset.objects.for_tenant(str(tenant.pk))
        .filter(asset_type__in=(AssetType.SOCIAL_HANDLE, AssetType.APP_IDENTIFIER),
                normalised_value=handle)
        .exists()
    ):
        return True

    for executive in Executive.objects.for_tenant(str(tenant.pk)).filter(is_active=True):
        official = executive.official_handles or {}
        if not isinstance(official, dict):
            continue
        declared = official.get(platform) or official.get(str(platform))
        if declared and H.normalise(str(declared)) == handle:
            return True
    return False


def _capture_profile(tenant, record: ProfileRecord, summary: SocialSummary):  # type: ignore[no-untyped-def]
    """Capture the public profile page as evidence (FR-SOC-06).

    Tolerated failure, like the domain path's: a profile that will not render is
    still a profile worth raising on its name and its follower count. Instagram
    and Facebook in particular serve a login wall to a logged-out browser, so
    the capture is frequently a picture of a login wall — which is stored
    honestly as what it is rather than discarded, exactly as a
    ``capture_failure`` is.
    """
    if not record.profile_url:
        return None
    try:
        return capture_provider().capture(
            record.profile_url,
            tenant_id=str(tenant.pk),
            timeout_seconds=settings.CAPTURE_TIMEOUT_SECONDS,
        )
    except AdapterUnavailable as exc:
        summary.notes["capture"] = exc.detail or str(exc)
        return None
    except Exception as exc:  # noqa: BLE001 - a capture must not end a pass
        logger.warning("profile capture failed", extra={"url": record.profile_url})
        summary.errors.append(f"capture {record.profile_url}: {exc}")
        return None


def _observe(
    record: ProfileRecord, *, term: str, name_score: float, asset
) -> Observation:
    """Flatten a profile into what the scoring engine reads.

    Most of the ``Observation`` stays at its default, and that is correct rather
    than lazy: a profile genuinely has no registrar, no certificate and no
    nameservers, and filling those in with a plausible-looking zero would make
    the domain rules fire on evidence nobody gathered.
    """
    bio = f"{record.display_name} {record.bio}".lower()

    return Observation(
        abuse_type=_abuse_type_for(record, term=term),
        hosting_state=HostingState.NOT_APPLICABLE,
        # A profile that exists is reachable, which is what `live` reads.
        resolves=True,
        name_similarity=name_score,
        claims_official_status=any(claim in bio for claim in OFFICIAL_CLAIMS),
        solicits_payment=any(phrase in bio for phrase in PAYMENT_SOLICITATIONS),
        platform_verified=record.verified,
        follower_count=record.followers,
        brand_term_in_label=H.contains_brand(record.handle, term),
        title_contains_brand=H.contains_brand(record.display_name, term),
        asset_severity_floor=asset.severity_floor or "",
    )


def _abuse_type_for(record: ProfileRecord, *, term: str) -> str:
    """Impersonation of a company, or of a person."""
    if record.platform in {Platform.APP_STORE, Platform.GOOGLE_PLAY}:
        # There is no app-impersonation abuse type; a cloned app is a cloned
        # login surface by intent, and that is the type the playbooks route on.
        return AbuseType.CLONED_LOGIN
    if record.platform in SOCIAL_PLATFORMS:
        return AbuseType.SOCIAL_IMPERSONATION
    return AbuseType.SOCIAL_IMPERSONATION


@transaction.atomic
def _raise_finding(
    *, tenant, asset, run: ScanRun, candidate: Candidate, summary: SocialSummary,
    record: ProfileRecord, handle: str, identity: str, observation: Observation,
    provisional, capture,
) -> Finding:
    """Create the finding, its case, its evidence and its score.

    ``provisional`` is the score the caller already computed to decide whether
    this was worth raising at all. Passed in rather than recomputed: scoring
    reads every enabled rule row, and doing it twice would double that for a
    result that cannot have changed in between.
    """
    import json

    from apps.cases.services import open_or_update_case
    from apps.evidence.services import store_artifact, store_capture
    from apps.scoring.services import apply_score

    outcome = open_or_update_case(
        tenant=tenant,
        identity=identity,
        identifier=record.handle or handle,
        confusable=False,
        severity=provisional.severity,
        abuse_type=observation.abuse_type,
        hosting_state=HostingState.NOT_APPLICABLE,
        source=run.source,
        platform=record.platform,
        score=provisional.score,
        score_max=provisional.score_max,
        milestone=Milestone.M2,
    )
    case = outcome.case

    finding = Finding.objects.create(
        tenant=tenant,
        case=case,
        candidate=candidate,
        scan_run=run,
        asset=asset,
        identity_key=identity,
        identifier=record.handle or handle,
        confusable=False,
        severity=provisional.severity,
        abuse_type=observation.abuse_type,
        hosting_state=HostingState.NOT_APPLICABLE,
        source=run.source,
        platform=record.platform,
        account_id=record.account_id[:128],
        milestone=Milestone.M2,
        score=provisional.score,
        score_max=provisional.score_max,
        final_url=record.profile_url[:1024],
        enrichment={
            "profile": {
                "displayName": record.display_name,
                "followers": record.followers,
                "posts": record.posts,
                "verified": record.verified,
                "createdAt": record.created_at.isoformat() if record.created_at else None,
                "avatarUrl": record.avatar_url,
                "bio": record.bio[:1000],
            },
            "discoveredVia": record.discovered_via,
            "sourceAdapter": record.source,
            "nameSimilarity": observation.name_similarity,
            "playbookKind": PLAYBOOK_KIND_FOR_PLATFORM.get(record.platform, "social"),
            "capture": {
                "title": capture.title if capture else "",
                "statusCode": capture.status_code if capture else None,
                "synthetic": bool(capture and capture.synthetic),
            },
            "raw": record.raw,
        },
    )

    apply_score(finding, observation)

    # The metadata is evidence in its own right (FR-SOC-06): the follower count
    # and the creation date are what a takedown request cites, and a screenshot
    # taken a week later will not show the numbers that were true today.
    store_artifact(
        case=case,
        finding=finding,
        kind=EvidenceKind.PROFILE_METADATA,
        data=json.dumps(
            {
                "platform": record.platform,
                "handle": record.handle,
                "accountId": record.account_id,
                "displayName": record.display_name,
                "profileUrl": record.profile_url,
                "followers": record.followers,
                "posts": record.posts,
                "verified": record.verified,
                "createdAt": record.created_at.isoformat() if record.created_at else None,
                "bio": record.bio,
                "observedAt": timezone.now().isoformat(),
                "source": record.source,
                "discoveredVia": record.discovered_via,
            },
            ensure_ascii=False,
            indent=2,
        ).encode(),
        content_type="application/json",
        note="Profile metadata as the platform reported it",
        note_ar="بيانات الحساب كما أوردتها المنصة",
        agent_version=record.source,
    )

    if capture is not None:
        store_capture(case=case, result=capture, finding=finding)

    case.score = finding.score
    case.score_max = finding.score_max
    case.save(update_fields=["score", "score_max", "updated_at"])

    if outcome.created:
        summary.raised += 1
    else:
        summary.updated += 1

    return finding


def preview_handles(term: str, *, cap: int = 150, platform: str = "") -> dict[str, Any]:
    """What the generator would produce, with no network call at all.

    The social counterpart of ``GET /detection/permutations/preview``, and for
    the same reason: it is the one way to show the engine working that cannot
    rate-limit, cannot cost quota and cannot touch anybody's infrastructure.
    """
    candidates = H.generate(term, cap=cap, platform=platform or None)
    available = H.generate(term, cap=10_000, platform=platform or None)
    return {
        "term": term,
        "platform": platform,
        "generated": len(candidates),
        "available": len(available),
        "classCounts": H.class_counts(candidates),
        "droppedClasses": sorted(
            set(H.class_counts(available)) - set(H.class_counts(candidates))
        ),
        "sample": [
            {
                "value": c.value,
                "kind": c.kind,
                "profileUrl": H.profile_url(platform, c.value) if platform else "",
            }
            for c in candidates[:60]
        ],
    }
