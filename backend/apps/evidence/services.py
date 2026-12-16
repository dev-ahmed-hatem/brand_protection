"""Storing and verifying evidence.

The write path is: hash the plaintext, link it into the case's chain, encrypt
under the tenant key, write to the tenant's prefix. In that order — the hash
is over the plaintext, so verification after a decrypt proves the *content*
rather than merely proving the ciphertext is intact.

Small textual artefacts (headers, RDAP, DNS) are kept inline and encrypted in
the row; screenshots and HARs go to the filesystem. The threshold is a
pragmatic one: a few hundred bytes of JSON in its own file costs an inode, a
path and a read for no benefit.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.common import crypto
from apps.common.errors import Conflict, NotFound
from apps.tenancy.services import tenant_dek

from .models import EvidenceChain, EvidenceObject

logger = logging.getLogger(__name__)

#: Artefacts at or below this size stay in the row rather than on disk.
INLINE_THRESHOLD_BYTES = 16 * 1024


def tenant_prefix(tenant_id: str, when: Any = None) -> Path:
    """``<tenant_id>/<yyyy>/<mm>`` — the namespacing in Architecture §5."""
    moment = when or timezone.now()
    return Path(str(tenant_id)) / f"{moment:%Y}" / f"{moment:%m}"


def absolute_path(relative: str) -> Path:
    """Resolve a stored path, refusing anything that escapes the root.

    Stored paths are ours, not user input — but evidence paths are built from
    data that originated outside the system, and a traversal here would read
    or write arbitrary files as the application user. The check is cheap and
    the failure it prevents is not.
    """
    root = Path(settings.EVIDENCE_ROOT).resolve()
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError(f"Evidence path {relative!r} escapes the evidence root")
    return candidate


# ── Writing ───────────────────────────────────────────────────────────────


@transaction.atomic
def store_artifact(
    *,
    case,  # apps.cases.models.Case
    kind: str,
    data: bytes,
    content_type: str = "application/octet-stream",
    finding=None,
    note: str = "",
    note_ar: str = "",
    agent_version: str = "",
) -> EvidenceObject:
    """Hash, chain, encrypt and store one artefact."""
    tenant_id = str(case.tenant_id)

    chain, _ = EvidenceChain.objects.select_for_update().get_or_create(case=case)
    index = chain.head_index + 1

    sha256 = crypto.sha256_hex(data)
    link = crypto.chain_hash(chain.head_hash, sha256)

    key_row = _active_key(tenant_id)
    dek = tenant_dek(tenant_id)
    ciphertext = crypto.encrypt_with_dek(dek, data)

    inline = len(data) <= INLINE_THRESHOLD_BYTES
    storage_path = ""

    if not inline:
        relative = tenant_prefix(tenant_id) / f"{sha256[:2]}" / f"{sha256}.enc"
        target = absolute_path(str(relative))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(ciphertext, encoding="utf-8")
        storage_path = str(relative).replace("\\", "/")

    obj = EvidenceObject.objects.create(
        tenant_id=tenant_id,
        case=case,
        finding=finding,
        kind=kind,
        content_type=content_type,
        byte_size=len(data),
        sha256=sha256,
        prev_sha256=chain.head_hash,
        chain_hash=link,
        chain_index=index,
        tenant_key=key_row,
        capture_agent_version=agent_version,
        inline_payload=ciphertext if inline else "",
        storage_path=storage_path,
        note=note,
        note_ar=note_ar,
        last_verified_at=timezone.now(),
        last_verify_ok=True,
    )

    chain.head_index = index
    chain.head_hash = link
    chain.save(update_fields=["head_index", "head_hash", "updated_at"])

    return obj


def _active_key(tenant_id: str):  # type: ignore[no-untyped-def]
    from apps.tenancy.services import active_key

    return active_key(tenant_id)


def store_capture(*, case, result, finding=None) -> list[EvidenceObject]:
    """Store every artefact from one capture, in order.

    Order matters: the chain index is the order artefacts were captured, and a
    manifest in a takedown cites them by index as well as by hash.
    """
    stored: list[EvidenceObject] = []
    for artifact in result.artifacts:
        stored.append(
            store_artifact(
                case=case,
                finding=finding,
                kind=artifact.kind,
                data=artifact.data,
                content_type=artifact.content_type,
                note=artifact.note,
                note_ar=artifact.note_ar,
                agent_version=result.agent_version,
            )
        )
    return stored


# ── Reading ───────────────────────────────────────────────────────────────


def read_plaintext(obj: EvidenceObject, *, verify: bool = True) -> bytes:
    """Decrypt an artefact, verifying its hash (FR-CAP-03).

    Verification on every read is the requirement, and it is also the only
    way a silent corruption or a tampered file is ever noticed — nobody runs
    an integrity sweep between a capture and the report that cites it.
    """
    ciphertext = obj.inline_payload
    if not ciphertext:
        if not obj.storage_path:
            raise NotFound(f"Evidence object {obj.pk} has no stored payload")
        path = absolute_path(obj.storage_path)
        if not path.exists():
            _mark_verified(obj, ok=False)
            raise NotFound(
                f"Evidence file for {obj.pk} is missing from the evidence store"
            )
        ciphertext = path.read_text(encoding="utf-8")

    plaintext = crypto.decrypt_with_dek(tenant_dek(str(obj.tenant_id)), ciphertext)

    if verify:
        ok = crypto.sha256_hex(plaintext) == obj.sha256
        _mark_verified(obj, ok=ok)
        if not ok:
            # A Conflict rather than a ValueError: this is reachable from three
            # endpoints — download, verify, and the inline image — and a bare
            # ValueError reaches a client as a 500 with nothing for the screen
            # to say. It is also not a programming error: the stored bytes
            # really do not match the digest they were recorded with, which is
            # a fact an auditor needs stated rather than a stack trace. The
            # same refusal `apps.reporting.services.artifact_bytes` makes, for
            # the same reason.
            raise Conflict(
                f"Evidence object {obj.pk} failed hash verification: the stored "
                f"bytes do not match the digest recorded when it was captured, "
                f"so this is not the artefact that was collected.",
                message_ar=(
                    "فشل التحقق من بصمة الدليل: المحتوى المخزَّن لا يطابق "
                    "البصمة المُسجَّلة عند الالتقاط."
                ),
            )

    return plaintext


def _mark_verified(obj: EvidenceObject, *, ok: bool) -> None:
    obj.last_verified_at = timezone.now()
    obj.last_verify_ok = ok
    obj.save(update_fields=["last_verified_at", "last_verify_ok"])


def inert_text(obj: EvidenceObject, *, limit: int = 20_000) -> str:
    """A textual artefact as escaped-safe text (FR-CAP-06).

    Returned as text for a screen to display escaped, never as markup to
    render. Truncated because a DOM capture can be megabytes and no case
    screen needs all of it inline.
    """
    try:
        raw = read_plaintext(obj)
    except (NotFound, ValueError) as exc:
        return f"[evidence unavailable: {exc}]"

    text = raw.decode("utf-8", errors="replace")
    if len(text) > limit:
        return text[:limit] + f"\n… truncated, {len(text) - limit} further characters"
    return text


def list_for_case(case_id: str) -> list[EvidenceObject]:
    return list(
        EvidenceObject.objects.filter(case_id=case_id).order_by("chain_index")
    )


# ── Verification (FR-AUD-06) ──────────────────────────────────────────────


@dataclass(slots=True)
class EvidenceVerification:
    checked: int = 0
    failed: int = 0
    findings: list[dict[str, Any]] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.failed == 0


def verify_case_chain(case_id: str) -> EvidenceVerification:
    """Recompute one case's evidence chain, link by link."""
    result = EvidenceVerification()
    objects = list_for_case(case_id)
    chain = EvidenceChain.objects.filter(case_id=case_id).first()

    prev_hash = ""
    expected_index = 1

    for obj in objects:
        result.checked += 1

        if obj.chain_index != expected_index:
            result.failed += 1
            result.findings.append(
                {
                    "kind": "evidence_chain",
                    "caseId": str(case_id),
                    "evidenceId": str(obj.pk),
                    "problem": (
                        f"chain index jumps from {expected_index - 1} to "
                        f"{obj.chain_index}; an object is missing"
                    ),
                }
            )
            return result

        if obj.prev_sha256 != prev_hash:
            result.failed += 1
            result.findings.append(
                {
                    "kind": "evidence_chain",
                    "caseId": str(case_id),
                    "evidenceId": str(obj.pk),
                    "problem": "recorded predecessor hash does not match",
                }
            )
            return result

        if crypto.chain_hash(prev_hash, obj.sha256) != obj.chain_hash:
            result.failed += 1
            result.findings.append(
                {
                    "kind": "evidence_chain",
                    "caseId": str(case_id),
                    "evidenceId": str(obj.pk),
                    "problem": "chain link hash does not match",
                }
            )
            return result

        # Content check. Tiering moves the bytes offsite and leaves a stub, so
        # a tiered object's content is not re-hashed here — the chain still
        # verifies and the absence is reported as information, not a failure.
        if obj.tiered_at is None:
            try:
                read_plaintext(obj, verify=True)
            except (NotFound, Conflict) as exc:
                result.failed += 1
                result.findings.append(
                    {
                        "kind": "evidence_content",
                        "caseId": str(case_id),
                        "evidenceId": str(obj.pk),
                        "problem": str(exc),
                    }
                )

        prev_hash = obj.chain_hash
        expected_index += 1

    if chain is not None and (
        chain.head_index != len(objects)
        or (objects and chain.head_hash != prev_hash)
    ):
        result.failed += 1
        result.findings.append(
            {
                "kind": "evidence_chain",
                "caseId": str(case_id),
                "problem": (
                    f"chain head records {chain.head_index} objects but "
                    f"{len(objects)} are present; objects were removed from the end"
                ),
            }
        )

    return result


def verify_all_evidence() -> EvidenceVerification:
    """Verify every case's evidence chain. Called by the integrity sweep."""
    from apps.common.context import cross_tenant_read

    total = EvidenceVerification()

    with cross_tenant_read("integrity verification"):
        # order_by() clears any Meta.ordering before DISTINCT; see the note
        # in apps/audit/services.verify_all_chains for why that matters.
        case_ids = list(
            EvidenceChain.objects.order_by()
            .values_list("case_id", flat=True)
            .distinct()
        )

    for case_id in case_ids:
        one = verify_case_chain(str(case_id))
        total.checked += one.checked
        total.failed += one.failed
        total.findings.extend(one.findings)

    return total


def verify_for_report(case_ids: list[str]) -> tuple[bool, list[dict[str, Any]]]:
    """Verify every object a report is about to cite (FR-CAP-03).

    A report that cites evidence which no longer verifies must not be issued
    silently; the caller records the result on the report instance.
    """
    findings: list[dict[str, Any]] = []
    for case_id in case_ids:
        result = verify_case_chain(case_id)
        findings.extend(result.findings)
    return (not findings), findings
