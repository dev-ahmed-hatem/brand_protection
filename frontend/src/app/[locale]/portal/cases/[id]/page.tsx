import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { portalCase } from "@/lib/data";
import { fmtDate, fmtDateTime, fmtNum } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  Chevron,
  DataRow,
  DateText,
  Hash,
  Identifier,
  Note,
  Num,
  SeverityBanner,
  StateChip,
  TableWrap,
  TD,
  TH,
} from "@/components/ui/primitives";
import { CapturedPageMock } from "@/components/domain/evidence";

/* No `generateStaticParams`: nothing on this route is prerendered. The ids
   are per-tenant data behind an authenticated endpoint, so there is no
   build-time answer to "which ones?" — and guessing one would bake a client
   into the build. Cache Components rejects an empty list outright, which is
   the same conclusion stated by the framework. */

/* Tenant case view.
 *
 * Same case, deliberately less of it. Evidence and status yes; agent audit
 * internals, provider correspondence and internal comments no — the
 * stripping happens in await portalCase() so a screen cannot leak by forgetting.
 * The one action a tenant user has here is confirming remediation. */

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function PortalCaseDetail({
  params,
}: {
  params: Promise<{ locale: string; id: string }>;
}) {
  const { locale, id } = await params;
  if (!isLocale(locale)) notFound();
  const kase = await portalCase(id);
  if (!kase) notFound();

  const t = makeT(locale);
  const confirmed = Boolean(kase.remediationConfirmedBy);
  const canConfirm = kase.state === "resolved_removed" && !confirmed;

  const mockKind =
    kase.abuseType === "social_impersonation" || kase.abuseType === "executive_impersonation"
      ? "social"
      : kase.abuseType === "job_fraud"
        ? "careers"
        : kase.hostingState === "parked" || kase.hostingState === "unregistered"
          ? "parked"
          : "login";

  return (
    <div className="flex flex-col gap-5">
      <nav className="flex items-center gap-1.5 text-body text-ink-3">
        <Link href={`/${locale}/portal/cases`} className="hover:text-ink hover:underline">
          {t("portal.yourCases")}
        </Link>
        <Chevron size={11} />
        <span className="ident text-ink-2">{kase.ref}</span>
      </nav>

      <Card>
        <CardBody className="flex flex-col gap-4 px-5 py-4">
          <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
            <div className="flex min-w-0 flex-col gap-2">
              <div className="flex flex-wrap items-center gap-2.5">
                <SeverityBanner severity={kase.severity} label={t(`severity.${kase.severity}`)} />
                <StateChip state={kase.state} label={t(`state.${kase.state}`)} />
              </div>
              <h1 className="display min-w-0 text-head leading-tight">
                <Identifier value={kase.identifier} punycode={kase.punycode} confusable={kase.confusable} />
              </h1>
              <p className="text-body text-ink-3">
                {t(`abuse.${kase.abuseType}`)} · {t(`hosting.${kase.hostingState}`)}
              </p>
            </div>

            {canConfirm ? (
              <div className="flex shrink-0 flex-col items-end gap-1.5">
                <Button variant="primary" size="sm">
                  {t("portal.confirmRemediation")}
                </Button>
                <p className="max-w-[30ch] text-end text-meta leading-snug text-ink-3">
                  {t("portal.confirmHint")}
                </p>
              </div>
            ) : null}
          </div>

          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 border-t border-border pt-3.5 sm:grid-cols-4">
            {(
              [
                [t("cases.detected"), fmtDate(kase.firstDetected, locale), "date"],
                [t("cases.lastSeen"), fmtDate(kase.lastSeen, locale), "date"],
                [t("cases.detections"), fmtNum(kase.detections, locale), "num"],
                [t("cases.reference"), kase.ref, "ident"],
              ] as const
            ).map(([label, value, kind]) => (
              <div key={label} className="flex min-w-0 flex-col gap-0.5">
                <dt className="label">{label}</dt>
                <dd className="min-w-0 truncate text-ui text-ink">
                  {kind === "num" ? (
                    <Num>{value}</Num>
                  ) : kind === "date" ? (
                    <DateText>{value}</DateText>
                  ) : (
                    <span className="ident">{value}</span>
                  )}
                </dd>
              </div>
            ))}
          </dl>
        </CardBody>
      </Card>

      {confirmed ? (
        <Card className="border-ok/35 bg-ok-subtle/40">
          <CardBody className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5">
            <div>
              <p className="label">{t("portal.confirmed")}</p>
              <p className="mt-0.5 text-ui text-ink">
                {t("portal.confirmedBy")}: {kase.remediationConfirmedBy}
              </p>
            </div>
            <p className="text-body text-ink-3">
              <DateText>{fmtDateTime(kase.remediationConfirmedAt!, locale)}</DateText>
            </p>
          </CardBody>
        </Card>
      ) : null}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,400px)_1fr]">
        <Card>
          <CardHead title={t("caseDetail.evidence")} caption={t("portal.evidenceNote")} dense />
          <CardBody className="px-4 py-4">
            <CapturedPageMock kind={mockKind} label={kase.whois.finalUrl} locale={locale} />
          </CardBody>
        </Card>

        <div className="flex flex-col gap-5">
          <Card>
            <CardHead title={t("caseDetail.summary")} dense />
            <CardBody className="px-5 py-1">
              <dl className="flex flex-col">
                <DataRow label={t("caseDetail.finalUrl")} mono>
                  {kase.whois.finalUrl}
                </DataRow>
                {kase.whois.registrar !== "—" ? (
                  <DataRow label={t("caseDetail.registrar")}>{kase.whois.registrar}</DataRow>
                ) : null}
                {kase.whois.registeredAt ? (
                  <DataRow label={t("caseDetail.registered")}>
                    {fmtDate(kase.whois.registeredAt, locale)}
                  </DataRow>
                ) : null}
                {kase.whois.country !== "—" ? (
                  <DataRow label={t("caseDetail.country")}>{kase.whois.country}</DataRow>
                ) : null}
                {kase.takedown ? (
                  <>
                    <DataRow label={t("caseDetail.provider")}>{kase.takedown.provider}</DataRow>
                    <DataRow label={t("caseDetail.takedown")}>
                      {kase.takedown.submittedAt
                        ? fmtDate(kase.takedown.submittedAt, locale)
                        : t("state.pending_approval")}
                    </DataRow>
                  </>
                ) : null}
              </dl>
            </CardBody>
          </Card>

          {/* Evidence manifest with hashes: the tenant can verify the chain
              independently, which is the point of recording it. */}
          <Card>
            <CardHead title={t("caseDetail.evidenceManifest")} dense />
            <CardBody pad={false} className="px-2 py-2">
              <TableWrap>
                <thead>
                  <tr>
                    <TH>{t("caseDetail.evidence")}</TH>
                    <TH width="196px">{t("caseDetail.contentHash")}</TH>
                  </tr>
                </thead>
                <tbody>
                  {kase.evidence.slice(0, 6).map((e) => (
                    <tr key={e.id}>
                      <TD>
                        <span className="text-body text-ink">
                          {t(
                            {
                              screenshot_full: "caseDetail.fullPage",
                              screenshot_viewport: "caseDetail.viewport",
                              dom: "caseDetail.dom",
                              headers: "caseDetail.headers",
                              rdap: "caseDetail.rdap",
                              dns: "caseDetail.dns",
                              har: "caseDetail.har",
                              tls: "caseDetail.tls",
                              capture_failure: "health.failed",
                            }[e.kind],
                          )}
                        </span>
                      </TD>
                      <TD>
                        <Hash sha={e.sha256} verified={e.verified} />
                      </TD>
                    </tr>
                  ))}
                </tbody>
              </TableWrap>
              <div className="px-3 pb-1 pt-3">
                <Note tone="good">{t("caseDetail.hashVerified")}</Note>
              </div>
            </CardBody>
          </Card>
        </div>
      </div>

      {/* Client-visible comments only. */}
      <Card>
        <CardHead title={t("caseDetail.comments")} caption={t("portal.commentHint")} dense />
        <CardBody className="flex flex-col gap-4 px-5 py-4">
          {kase.comments.length ? (
            kase.comments.map((c) => (
              <div key={c.id} className="flex flex-col gap-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-body font-medium text-ink">{c.author}</span>
                  <span className="text-meta text-ink-3">{t(`roles.${c.role}`)}</span>
                  <span className="date ms-auto text-meta text-ink-3">
                    {fmtDateTime(c.at, locale)}
                  </span>
                </div>
                <p className="border-s-2 border-s-accent-border ps-3 text-ui leading-relaxed text-ink-2">
                  {locale === "ar" ? c.bodyAr : c.body}
                </p>
              </div>
            ))
          ) : (
            <p className="py-2 text-ui text-ink-3">{t("common.noResults")}</p>
          )}

          <div className="flex flex-col gap-2 border-t border-border pt-4">
            <label className="label" htmlFor="portal-comment">
              {t("portal.addComment")}
            </label>
            <textarea
              id="portal-comment"
              rows={3}
              className="w-full rounded-sm border border-border-strong bg-surface px-3 py-2 text-ui text-ink placeholder:text-muted"
              placeholder={t("portal.commentHint")}
            />
            <div className="flex justify-end">
              <Button variant="primary" size="sm">
                {t("caseDetail.addComment")}
              </Button>
            </div>
          </div>
        </CardBody>
      </Card>
    </div>
  );
}
