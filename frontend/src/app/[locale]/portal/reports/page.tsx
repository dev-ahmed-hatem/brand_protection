import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { listReports, portalTenantId } from "@/lib/data";
import { fmtDate, fmtDateTime, fmtNum } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  EmptyState,
  Hash,
  Note,
  SectionHead,
  cn,
} from "@/components/ui/primitives";

/* Tenant report list. Reports the tenant may download, including superseded
 * versions — a prior version stays retrievable with its issue date, which is
 * the whole value of versioning them. */

export default async function PortalReportsPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  const reports = listReports(portalTenantId).filter((r) => r.status !== "generating");

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title={t("nav.reports")} caption={t("reports.subtitle")} />

      {reports.length ? (
        <div className="flex flex-col gap-4">
          {reports.map((r) => (
            <Card key={r.id} className={cn(r.status === "superseded" && "bg-surface-2/60")}>
              <CardBody className="flex flex-wrap items-start justify-between gap-x-6 gap-y-4 px-5 py-4">
                <div className="flex min-w-0 flex-col gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={cn(
                        "inline-flex items-center rounded-[var(--radius-ctl)] border px-1.5 py-0.5 text-[11px] font-medium",
                        r.status === "issued"
                          ? "border-ok/30 bg-ok-soft text-ok"
                          : "border-line bg-surface-2 text-muted",
                      )}
                    >
                      {r.status === "issued" ? t("reports.issued") : t("reports.superseded")}
                    </span>
                    <span className="num rounded-[2px] border border-line bg-surface px-1.5 py-px text-[11px] font-semibold text-ink-2">
                      v{r.version}
                    </span>
                    <span className="rounded-[2px] border border-line bg-surface px-1.5 py-px text-[11px] text-ink-3">
                      {r.mode === "detailed" ? t("reports.detailed") : t("reports.executive")}
                    </span>
                    <span className="rounded-[2px] border border-line bg-surface px-1.5 py-px text-[11px] uppercase text-ink-3">
                      {r.language}
                    </span>
                  </div>

                  <h2
                    className="display min-w-0 text-[16px] leading-snug"
                    lang={r.language}
                    dir={r.language === "ar" ? "rtl" : "ltr"}
                  >
                    {r.name}
                  </h2>

                  <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-ink-3">
                    <span className="num">
                      {fmtDate(r.periodStart, locale)} — {fmtDate(r.periodEnd, locale)}
                    </span>
                    <span aria-hidden>·</span>
                    <span className="num">
                      {fmtNum(r.pages, locale)} {locale === "ar" ? "صفحة" : "pages"}
                    </span>
                    <span aria-hidden>·</span>
                    <span className="num">{fmtDateTime(r.generatedAt, locale)}</span>
                  </p>

                  <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11.5px] text-ink-3">
                    <span className="label">{t("reports.templateVersion")}</span>
                    <span className="ident">{r.templateVersion}</span>
                    <span aria-hidden>·</span>
                    <Hash sha={r.sha256} verified label={t("caseDetail.contentHash")} />
                  </p>
                </div>

                <div className="flex shrink-0 flex-wrap gap-1.5">
                  {r.formats.map((f) => (
                    <Button key={f} size="sm" variant={f === "pdf" ? "primary" : "default"}>
                      {f.toUpperCase()}
                    </Button>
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
