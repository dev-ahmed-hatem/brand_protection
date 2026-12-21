import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { portalReports, reportDownloadHref } from "@/lib/data";
import { fmtDate, fmtDateTime, fmtNum, lri } from "@/lib/format";
import {
  Card,
  CardBody,
  DateText,
  EmptyState,
  Hash,
  Note,
  SectionHead,
  cn,
} from "@/components/ui/primitives";
import { IconDownload } from "@/components/chrome/icons";

/* Tenant report list. Reports the tenant may download, including superseded
 * versions — a prior version stays retrievable with its issue date, which is
 * the whole value of versioning them.
 *
 * The format controls are links, not buttons: each one is a GET that returns
 * a file, and the endpoint verifies the artefact against the hash it was
 * issued with before serving a byte of it. So a download that works is also
 * a statement that the file is the one that was issued — which is the claim
 * the hash beside it is making, and the reason it is worth making twice.
 *
 * There is nothing here to press that changes anything, and that is the
 * design rather than an omission: a client reads reports, and the one report
 * decision they have — who receives them — is on the settings screen. */

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function PortalReportsPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  const reports = (await portalReports()).filter((r) => r.status !== "generating");

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title={t("nav.reports")} caption={t("reports.subtitle")} />

      {reports.length ? (
        <div className="flex flex-col gap-4">
          {reports.map((r) => (
            <Card key={r.id} className={cn(r.status === "superseded" && "bg-sunken/60")}>
              <CardBody className="flex flex-wrap items-start justify-between gap-x-6 gap-y-4 px-5 py-4">
                <div className="flex min-w-0 flex-col gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={cn(
                        "inline-flex items-center rounded-sm border px-1.5 py-0.5 text-meta font-medium",
                        r.status === "issued"
                          ? "border-ok/30 bg-ok-subtle text-ok-ink"
                          : "border-border bg-sunken text-muted",
                      )}
                    >
                      {r.status === "issued" ? t("reports.issued") : t("reports.superseded")}
                    </span>
                    <span className="num rounded-xs border border-border bg-surface px-1.5 py-px text-meta font-semibold text-ink-2">
                      v{r.version}
                    </span>
                    <span className="rounded-xs border border-border bg-surface px-1.5 py-px text-meta text-ink-3">
                      {r.mode === "detailed" ? t("reports.detailed") : t("reports.executive")}
                    </span>
                    <span className="rounded-xs border border-border bg-surface px-1.5 py-px text-meta uppercase text-ink-3">
                      {r.language}
                    </span>
                  </div>

                  <h2
                    className="display min-w-0 text-subhead leading-snug"
                    lang={r.language}
                    dir={r.language === "ar" ? "rtl" : "ltr"}
                  >
                    {r.name}
                  </h2>

                  <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-body text-ink-3">
                    <span className="date">
                      {fmtDate(r.periodStart, locale)} — {fmtDate(r.periodEnd, locale)}
                    </span>
                    <span aria-hidden>·</span>
                    <span className="num">
                      {fmtNum(r.pages, locale)} {locale === "ar" ? "صفحة" : "pages"}
                    </span>
                    <span aria-hidden>·</span>
                    <span className="date">{fmtDateTime(r.generatedAt, locale)}</span>
                  </p>

                  <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-meta text-ink-3">
                    <span className="label">{t("reports.templateVersion")}</span>
                    <span className="ident">{r.templateVersion}</span>
                    <span aria-hidden>·</span>
                    {/* FR-CAP-03 — the tick is a claim about the evidence
                        this report cites. A report whose evidence no longer
                        verifies does not get one, and says so below. */}
                    <Hash
                      sha={r.sha256}
                      verified={r.evidenceVerified}
                      label={t("caseDetail.contentHash")}
                    />
                  </p>

                  {r.publishedAt ? (
                    <p className="text-meta text-ink-3">
                      {t("reports.issuedToYou")}{" "}
                      <DateText>{fmtDateTime(r.publishedAt, locale)}</DateText>
                    </p>
                  ) : null}

                  {r.evidenceVerified ? null : (
                    <Note tone="bad">{t("reports.evidenceUnverified")}</Note>
                  )}
                </div>

                <div className="flex shrink-0 flex-wrap gap-1.5">
                  {r.formats.map((f) => (
                    /* A link rather than a form: the response is a file, and
                       no server action can hand a browser one. `download`
                       asks the browser to save rather than navigate. */
                    <a
                      key={f}
                      href={reportDownloadHref(r.id, f)}
                      download
                      title={lri(`${t("common.download")} ${f.toUpperCase()}`)}
                      className={cn(
                        "tap press t-fast inline-flex h-7 items-center justify-center gap-1.5 whitespace-nowrap rounded-sm border px-2.5 text-body font-medium",
                        f === "pdf"
                          ? "border-transparent bg-accent text-accent-on shadow-sm hover:bg-accent-hover"
                          : "border-border bg-surface text-ink shadow-xs hover:border-border-strong hover:bg-sunken",
                      )}
                    >
                      <IconDownload className="size-4" />
                      {f.toUpperCase()}
                    </a>
                  ))}
                </div>
              </CardBody>
            </Card>
          ))}
        </div>
      ) : (
        <Card>
          <EmptyState title={t("common.noResults")} hint={t("common.noResultsHint")} />
        </Card>
      )}

      <Note tone="good">{t("reports.immutableHint")}</Note>
    </div>
  );
}
