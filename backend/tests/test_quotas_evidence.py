"""Quotas, evidence integrity and report versioning.

Three acceptance criteria:

* AC-M1-09 — "Quota enforcement demonstrated: exceeding the asset limit is
  refused with a clear message; an override is applied and the change appears
  in the quota change history."
* AC-M1-03 — a detection produces evidence (screenshot, DOM, headers, RDAP,
  DNS), each object hash-verified.
* AC-M1-07 — "A second generation of the same report produces a new version;
  the first remains retrievable and unaltered."
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from django.utils import timezone

from apps.common.context import system_context, tenant_context
from apps.common.errors import Conflict, QuotaExceeded, ValidationFailed

pytestmark = pytest.mark.django_db


# ── Quotas (FR-QTA, AC-M1-09) ─────────────────────────────────────────────


def test_package_limits_are_data_not_code(packages):
    """FR-QTA-01 — "stored as data, not encoded in application logic"."""
    basic = packages["basic"]

    assert basic.limit("domains") == "5"
    assert basic.limit("takedowns") == "10"
    assert basic.limit("interval") == "daily"
    assert packages["enterprise"].limit("takedowns") == "unlimited"


def test_exceeding_the_asset_limit_is_refused_with_a_clear_message(
    basic_tenant, operator_admin, acting
):
    """AC-M1-09, first half.

    The message names the limit and both numbers, because "quota exceeded"
    alone tells an operator_admin nothing about which override to apply.
    """
    from apps.assets.services import create_asset

    with acting(operator_admin, basic_tenant):
        for index in range(5):
            create_asset(
                basic_tenant,
                label=f"Domain {index}",
                asset_type="domain",
                value=f"owned-{index}.example",
            )

        with pytest.raises(QuotaExceeded) as caught:
            create_asset(
                basic_tenant,
                label="One too many",
                asset_type="domain",
                value="overflow.example",
            )

    message = caught.value.message
    assert "5 of 5" in message
    assert "override" in message.lower()
    assert caught.value.detail["limit"] == 5
    assert caught.value.detail["used"] == 5
    assert caught.value.message_ar  # refusals are bilingual (FR-I18N)


def test_an_override_lifts_the_limit_and_appears_in_the_history(
    basic_tenant, operator_admin, acting
):
    """AC-M1-09, second half."""
    from apps.assets.services import create_asset
    from apps.tenancy.quotas import effective_limit
    from apps.tenancy.services import apply_override, override_history

    with acting(operator_admin, basic_tenant):
        for index in range(5):
            create_asset(
                basic_tenant,
                label=f"Domain {index}",
                asset_type="domain",
                value=f"owned-{index}.example",
            )

        apply_override(
            basic_tenant,
            limit_name="domains",
            new_value="8",
            reason="Client acquired two subsidiaries this quarter",
            reason_ar="استحوذ العميل على شركتين تابعتين هذا الربع",
        )

        # The limit has moved, so the write that was refused now succeeds.
        asset = create_asset(
            basic_tenant,
            label="Now permitted",
            asset_type="domain",
            value="subsidiary.example",
        )
        assert asset.pk

        limit = effective_limit(basic_tenant, "domains")
        assert limit.effective_value == "8"
        assert limit.package_value == "5"
        assert limit.overridden

        history = override_history(basic_tenant, "domains")

    assert len(history) == 1
    assert history[0].old_value == "5"
    assert history[0].new_value == "8"
    assert history[0].reason
    assert str(history[0].changed_by_id) == str(operator_admin.pk)


def test_an_override_must_record_why(basic_tenant, operator_admin, acting):
    from apps.tenancy.services import apply_override

    with acting(operator_admin, basic_tenant), pytest.raises(ValidationFailed):
        apply_override(basic_tenant, limit_name="domains", new_value="50", reason="  ")


def test_override_history_is_append_only_in_effect(
    basic_tenant, operator_admin, acting
):
    """FR-QTA-03 — the history is the table, not a side effect of the log.

    Changing an override writes another row, so the quota screen can show who
    moved a limit, from what, to what and why.
    """
    from apps.tenancy.services import apply_override, override_history

    with acting(operator_admin, basic_tenant):
        apply_override(basic_tenant, limit_name="domains", new_value="8", reason="first")
        apply_override(basic_tenant, limit_name="domains", new_value="12", reason="second")
        history = override_history(basic_tenant, "domains")

    assert len(history) == 2
    # Newest first, and the second override records the first as its origin.
    assert history[0].new_value == "12"
    assert history[0].old_value == "8"
    assert history[1].new_value == "8"
    assert history[1].old_value == "5"


def test_cadence_cannot_beat_the_package_minimum(basic_tenant, operator_admin, acting):
    """FR-SCH-03 — a Basic package cannot quietly scan hourly."""
    from apps.assets.services import create_asset

    with acting(operator_admin, basic_tenant), pytest.raises(QuotaExceeded) as caught:
        create_asset(
            basic_tenant,
            label="Too eager",
            asset_type="domain",
            value="eager.example",
            cadence_override="hourly",
        )

    assert "minimum scan interval" in caught.value.message


def test_a_recorded_override_permits_a_faster_cadence(
    basic_tenant, operator_admin, acting
):
    from apps.assets.services import create_asset, resolve_cadence
    from apps.tenancy.services import apply_override

    with acting(operator_admin, basic_tenant):
        apply_override(
            basic_tenant,
            limit_name="interval",
            new_value="hourly",
            reason="Paid uplift agreed for the pilot period",
        )
        asset = create_asset(
            basic_tenant,
            label="Now permitted",
            asset_type="domain",
            value="eager.example",
            cadence_override="hourly",
        )
        resolved = resolve_cadence(asset)

    assert resolved.cadence == "hourly"
    assert resolved.source == "asset_override"


def test_cadence_resolution_follows_the_declared_order(
    tenant_a, operator_admin, acting
):
    """FR-SCH-02 — asset override, then tenant+type, then tenant default,
    then package minimum."""
    from apps.assets.services import create_asset, resolve_cadence, set_asset_type_cadence

    with acting(operator_admin, tenant_a):
        plain = create_asset(
            tenant_a, label="Plain", asset_type="domain", value="plain.example"
        )
        # Tenant default (enterprise tenant_a defaults to daily from the
        # fixture, and enterprise permits hourly, so daily stands).
        assert resolve_cadence(plain).source == "tenant_default"

        set_asset_type_cadence(tenant_a, asset_type="domain", cadence="every_6h")
        plain.refresh_from_db()
        assert resolve_cadence(plain).source == "tenant_asset_type"
        assert resolve_cadence(plain).cadence == "every_6h"

        overridden = create_asset(
            tenant_a,
            label="Overridden",
            asset_type="domain",
            value="override.example",
            cadence_override="hourly",
        )
        assert resolve_cadence(overridden).source == "asset_override"
        assert resolve_cadence(overridden).cadence == "hourly"


def test_sandbox_submissions_do_not_consume_the_allowance(
    tenant_a, case_a, analyst, approver, acting, playbook, mailboxes
):
    """A submission that went nowhere must not be charged to a client."""
    from apps.cases.services import transition
    from apps.takedown.services import (
        approve,
        count_submitted_this_month,
        draft,
        request_approval,
        submit,
    )

    with acting(analyst, tenant_a):
        transition(case_a, "triaged")
        transition(case_a, "investigating")
        transition(case_a, "confirmed")
        takedown = draft(case_a, use_agent=False, subject="s", body="b").takedown
        request_approval(takedown)

    with acting(approver, tenant_a):
        approve(takedown)
        submit(takedown, sandbox=True)
        used = count_submitted_this_month(tenant_a)

    assert takedown.sandbox
    assert not takedown.consumed_quota
    assert used == 0


# ── Evidence (FR-CAP, AC-M1-03) ───────────────────────────────────────────


def test_a_capture_produces_the_artefact_set_the_requirement_names(
    tenant_a, case_a, scoring_rules
):
    """AC-M1-03 / FR-CAP-02 — screenshot, DOM, headers, RDAP, DNS, HAR, TLS."""
    from adapters.base import capture_provider
    from apps.evidence.services import store_capture

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        result = capture_provider().capture(
            "https://alpha-login.com/", tenant_id=str(tenant_a.pk)
        )
        stored = store_capture(case=case_a, result=result)

    kinds = {obj.kind for obj in stored}
    assert {"screenshot_full", "screenshot_viewport", "dom", "headers", "har", "tls"} <= kinds
    assert all(obj.sha256 for obj in stored)
    assert all(obj.byte_size > 0 for obj in stored)


def test_every_object_is_hash_verified_on_read(tenant_a, evidence_a):
    """FR-CAP-03 — verified on every read."""
    from apps.evidence.services import read_plaintext

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        for obj in evidence_a:
            payload = read_plaintext(obj, verify=True)
            assert payload
            obj.refresh_from_db()
            assert obj.last_verify_ok
            assert obj.last_verified_at is not None


def test_the_hash_is_over_the_plaintext_not_the_ciphertext(tenant_a, evidence_a):
    """Verification after a decrypt therefore proves the content."""
    from apps.common.crypto import sha256_hex
    from apps.evidence.services import read_plaintext

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        obj = evidence_a[0]
        plaintext = read_plaintext(obj, verify=False)

    assert sha256_hex(plaintext) == obj.sha256
    # The stored form is not the plaintext.
    assert obj.inline_payload != plaintext.decode()


def test_evidence_content_is_immutable(tenant_a, evidence_a):
    """FR-CAP-04 — re-capture creates a new object; it never overwrites."""
    with system_context("test"), tenant_context(str(tenant_a.pk)):
        obj = evidence_a[0]
        obj.sha256 = "0" * 64
        with pytest.raises(PermissionError, match="immutable"):
            obj.save()

        with pytest.raises(PermissionError, match="never deleted"):
            obj.delete()


def test_verification_metadata_may_still_be_updated(tenant_a, evidence_a):
    """A verification result legitimately changes after the fact; the bytes
    do not."""
    with system_context("test"), tenant_context(str(tenant_a.pk)):
        obj = evidence_a[0]
        obj.last_verify_ok = False
        obj.save(update_fields=["last_verify_ok"])
        obj.refresh_from_db()

    assert not obj.last_verify_ok


def test_the_evidence_chain_links_and_verifies(tenant_a, case_a, evidence_a):
    """FR-CAP-05 — deletion or reordering is detectable."""
    from apps.evidence.services import verify_case_chain

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        result = verify_case_chain(str(case_a.pk))

    assert result.passed
    assert result.checked == len(evidence_a)
    assert [obj.chain_index for obj in evidence_a] == [1, 2, 3]
    assert evidence_a[0].prev_sha256 == ""
    assert evidence_a[1].prev_sha256 == evidence_a[0].chain_hash


def test_a_removed_evidence_object_breaks_the_chain(tenant_a, case_a, evidence_a):
    from apps.evidence.models import EvidenceObject
    from apps.evidence.services import verify_case_chain

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        # Queryset delete bypasses the model guard, which is the only way to
        # create the scenario this test is about.
        EvidenceObject.objects.filter(pk=evidence_a[1].pk).delete()
        result = verify_case_chain(str(case_a.pk))

    assert not result.passed
    assert any("missing" in f["problem"] for f in result.findings)


def test_a_missing_file_is_reported_rather_than_crashing(tenant_a, case_a):
    """An absent artefact is an integrity finding, not an exception.

    The integrity screen exists to show exactly this, so it must survive it.
    """
    from apps.common.errors import NotFound
    from apps.evidence.services import read_plaintext, store_artifact

    big = b"x" * 20_000  # above the inline threshold, so it goes to disk

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        obj = store_artifact(case=case_a, kind="har", data=big)

        from apps.evidence.services import absolute_path

        absolute_path(obj.storage_path).unlink()

        with pytest.raises(NotFound, match="missing from the evidence store"):
            read_plaintext(obj)

        obj.refresh_from_db()
        assert not obj.last_verify_ok


def test_a_path_that_escapes_the_evidence_root_is_refused(tenant_a):
    from apps.evidence.services import absolute_path

    with pytest.raises(ValueError, match="escapes the evidence root"):
        absolute_path("../../etc/passwd")


def test_evidence_is_encrypted_with_the_tenant_key(tenant_a, evidence_a):
    """FR-TEN-04 — a per-tenant data encryption key.

    Destroying it is what makes crypto-shredding real, so the key has to be
    the one actually used.
    """
    with system_context("test"), tenant_context(str(tenant_a.pk)):
        obj = evidence_a[0]
        assert obj.tenant_key_id is not None

    # Another tenant's key cannot read it.
    from apps.common.crypto import KeyUnavailable, decrypt_with_dek, generate_dek

    with pytest.raises(KeyUnavailable):
        decrypt_with_dek(generate_dek(), obj.inline_payload)


def test_destroying_the_key_makes_evidence_unreadable(
    tenant_a, evidence_a, super_admin, acting
):
    """FR-FDB-08 — crypto-shredding, demonstrated.

    The rows stay so the erasure is provable; the content is gone.
    """
    from apps.common.crypto import TenantKeyDestroyed
    from apps.evidence.models import EvidenceObject
    from apps.evidence.services import read_plaintext
    from apps.tenancy.services import destroy_keys

    with acting(super_admin, tenant_a):
        destroyed = destroy_keys(tenant_a, reason="PDPL erasure request")

    assert destroyed >= 1

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        # The rows are still there — that is the point.
        assert EvidenceObject.objects.count() == len(evidence_a)
        with pytest.raises(TenantKeyDestroyed):
            read_plaintext(evidence_a[0])


# ── Report versioning (AC-M1-07) ──────────────────────────────────────────


@pytest.fixture
def report_template(db):
    from apps.reporting.services import create_template

    with system_context("test"):
        return create_template(name="Monthly report", name_ar="التقرير الشهري")


def test_regeneration_creates_a_new_version_and_keeps_the_first(
    tenant_a, case_a, report_template, scoring_rules
):
    """AC-M1-07, verbatim."""
    from apps.reporting.models import ReportInstance
    from apps.reporting.services import generate

    start = date(2026, 10, 1)
    end = date(2026, 10, 31)

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        first = generate(
            tenant_a,
            name="October report",
            period_start=start,
            period_end=end,
            use_agent=False,
        )
        first_hash = first.content_hash
        first_id = first.pk

        second = generate(
            tenant_a,
            name="October report",
            period_start=start,
            period_end=end,
            use_agent=False,
        )

        first.refresh_from_db()

        assert second.version_number == first.version_number + 1
        assert first.status == ReportInstance.Status.SUPERSEDED
        assert first.superseded_by_id == second.pk
        # Retrievable and unaltered.
        retrieved = ReportInstance.objects.get(pk=first_id)
        assert retrieved.content_hash == first_hash


def test_a_report_produces_pdf_csv_and_xlsx(
    tenant_a, case_a, report_template, scoring_rules
):
    """AC-M1-06 — rendered as PDF with a CSV/XLSX data export."""
    from apps.reporting.services import artifact_bytes, generate

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        instance = generate(
            tenant_a,
            name="Formats",
            period_start=date(2026, 10, 1),
            period_end=date(2026, 12, 31),
            use_agent=False,
        )

        assert set(instance.formats) == {"pdf", "csv", "xlsx"}

        for artifact in instance.artifacts.all():
            payload = artifact_bytes(artifact)
            assert payload
            assert artifact.sha256


def test_both_report_modes_render(tenant_a, case_a, report_template, scoring_rules):
    """AC-M1-06 — "in both detailed and executive-summary modes"."""
    from apps.reporting.services import collect, render_html, template_for

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        data = collect(tenant_a, period_start=date(2026, 1, 1), period_end=date(2026, 12, 31))
        version = template_for(tenant_a)

        from apps.reporting.models import ReportInstance

        for mode, should_contain in (
            ("detailed", "Findings detail"),
            ("executive_summary", "Executive summary"),
        ):
            instance = ReportInstance(
                tenant=tenant_a,
                name="Modes",
                period_start=data.period_start,
                period_end=data.period_end,
                mode=mode,
                language="en",
            )
            html = render_html(instance, data, version)
            assert should_contain in html

        # The detailed mode carries the findings table; the summary does not.
        detailed = ReportInstance(
            tenant=tenant_a, name="d", period_start=data.period_start,
            period_end=data.period_end, mode="detailed", language="en",
        )
        summary = ReportInstance(
            tenant=tenant_a, name="s", period_start=data.period_start,
            period_end=data.period_end, mode="executive_summary", language="en",
        )
        assert "Findings detail" in render_html(detailed, data, version)
        assert "Findings detail" not in render_html(summary, data, version)


def test_the_arabic_edition_is_rtl_and_keeps_latin_numerals(
    tenant_a, case_a, report_template, scoring_rules
):
    """FR-REP-08 / FR-I18N — a figure in a compliance report has to be
    comparable across both editions."""
    from apps.reporting.models import ReportInstance
    from apps.reporting.services import collect, render_html, template_for

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        data = collect(tenant_a, period_start=date(2026, 1, 1), period_end=date(2026, 12, 31))
        instance = ReportInstance(
            tenant=tenant_a,
            name="Arabic",
            period_start=data.period_start,
            period_end=data.period_end,
            mode="detailed",
            language="ar",
        )
        html = render_html(instance, data, template_for(tenant_a))

    assert 'dir="rtl"' in html
    assert 'lang="ar"' in html
    assert "الملخص التنفيذي" in html
    # Logical properties, not left/right margins — that is what makes the RTL
    # edition correct rather than mirrored by hand.
    assert "padding-inline" in html
    assert "text-align: start" in html
    # Latin numerals in both editions.
    assert "tabular-nums" in html


def test_a_report_states_when_its_evidence_failed_verification(
    tenant_a, case_a, evidence_a, report_template, scoring_rules
):
    """FR-CAP-03 — a report that cites unverifiable evidence must say so."""
    from apps.evidence.models import EvidenceObject
    from apps.reporting.services import generate

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        # Remove one object from the middle so the chain no longer verifies.
        EvidenceObject.objects.filter(pk=evidence_a[1].pk).delete()

        instance = generate(
            tenant_a,
            name="Broken evidence",
            period_start=date(2026, 1, 1),
            period_end=date(2026, 12, 31),
            use_agent=False,
        )

    assert not instance.evidence_verified


def test_a_template_version_is_immutable(report_template):
    """AC-M1-07 — publish a new version rather than editing one."""
    from apps.reporting.services import publish_version

    with system_context("test"):
        version = publish_version(report_template, label="2.0")

        version.html_en = "<p>edited</p>"
        with pytest.raises(PermissionError, match="immutable"):
            version.save()


def test_locked_sections_cannot_be_removed(report_template):
    """A report without its evidence manifest or methodology note implies a
    guarantee nobody made (RISK-10)."""
    from apps.reporting.services import publish_version

    with system_context("test"):
        version = publish_version(
            report_template,
            sections=[
                {"id": "cover", "included": False},
                {"id": "evidence", "included": False},
                {"id": "methodology", "included": False},
                {"id": "findings", "included": False},
            ],
            label="3.0",
        )

    by_id = {s["id"]: s for s in version.sections}
    assert by_id["cover"]["included"]
    assert by_id["evidence"]["included"]
    assert by_id["methodology"]["included"]
    # A section that is not locked may genuinely be switched off.
    assert not by_id["findings"]["included"]


def test_export_links_expire(
    tenant_a, case_a, scoring_rules, analyst, acting, django_capture_on_commit_callbacks
):
    """FR-FDB-04 — download links are time-limited."""
    from apps.reporting.models import ExportJob
    from apps.reporting.services import expire_stale_exports, export_bytes, request_export

    # The export is queued with transaction.on_commit, which never fires
    # inside a test's wrapping transaction unless it is captured.
    with acting(analyst, tenant_a), django_capture_on_commit_callbacks(execute=True):
        job = request_export(tenant_a, kind="detailed", fmt="csv")

    job.refresh_from_db()
    assert job.status == ExportJob.Status.READY
    assert job.downloadable

    with system_context("test"), tenant_context(str(tenant_a.pk)):
        payload = export_bytes(job)
        assert payload.startswith(b"\xef\xbb\xbf")  # BOM, so Excel reads Arabic

        ExportJob.unsafe.filter(pk=job.pk).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )
        assert expire_stale_exports() == 1

        job.refresh_from_db()
        assert job.status == ExportJob.Status.EXPIRED
        with pytest.raises(Conflict, match="expired"):
            export_bytes(job)
