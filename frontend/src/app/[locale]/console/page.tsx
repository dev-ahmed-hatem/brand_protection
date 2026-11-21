import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import {
  caseCounts,
  listCases,
  listTenants,
  medianTimeToRemoval,
  reviewQueue,
  severityMix,
} from "@/lib/data";
import { SOURCE_HEALTH, TREND } from "@/lib/mock/ops";
import { age, fmtNum, sevFill } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  Identifier,
  MilestoneTag,
  Meter,
  Note,
  SectionHead,
  SeverityChip,
  StateChip,
  StatTile,
  TD,
  TH,
  TableWrap,
  TenantMark,
  cn,
} from "@/components/ui/primitives";
import { DetectionTrend, SeverityDistribution } from "@/components/domain/charts";
import type { Severity } from "@/lib/types";

export default async function DashboardPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  const counts = caseCounts();
  const queue = reviewQueue();
  const mix = severityMix();
  const median = medianTimeToRemoval();
  const tenants = listTenants();

  /* "Needs attention first" is deliberately not just "newest". It is the
     highest severity that has waited longest, which is the order an
     analyst should actually work. */
  const attention = listCases({ openOnly: true, sort: "severity" })
    .filter((c) => c.severity === "critical" || c.severity === "high")
    .sort((a, b) => new Date(a.lastSeen).getTime() - new Date(b.lastSeen).getTime())
    .slice(0, 6);

  const sevLabels = {
    critical: t("severity.critical"),
    high: t("severity.high"),
    medium: t("severity.medium"),
    low: t("severity.low"),
    informational: t("severity.informational"),
  } as Record<Severity, string>;

  return (
    <div className="flex flex-col gap-6">
      <SectionHead title={t("dashboard.title")} caption={t("dashboard.subtitle")} />

      {/* Headline metrics. The first tile is the only one that is a call to
          action, so it is the only one that carries colour and a link. */}
      <Card>
        <CardBody className="grid grid-cols-1 gap-x-8 gap-y-6 px-5 py-5 sm:grid-cols-2 lg:grid-cols-4">
          <StatTile
            caption={t("dashboard.awaitingDecision")}
            value={fmtNum(queue.total, locale)}
            hint={t("dashboard.awaitingDecisionHint")}
            tone={queue.total > 0 ? "crit" : "ok"}
            trailing={
              <Link
                href={`/${locale}/console/review`}
                className="mt-0.5 inline-flex items-center gap-1 text-[12.5px] font-medium text-accent hover:underline"
              >
                {t("nav.review")}
                <svg viewBox="0 0 16 16" aria-hidden className="size-3 rtl:-scale-x-100">
                  <path d="M6 3l5 5-5 5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </Link>
            }
          />
          <StatTile
            caption={t("dashboard.openCases")}
            value={fmtNum(counts.open, locale)}
            hint={t("dashboard.openCasesHint")}
          />
          <StatTile
            caption={t("dashboard.removedThisMonth")}
            value={fmtNum(counts.removedThisMonth, locale)}
            hint={t("dashboard.removedHint")}
            tone="ok"
          />
          <StatTile
            caption={t("dashboard.medianTakedown")}
            value={
              <>
                {fmtNum(median, locale)}
                <span className="ms-1 text-[15px] font-normal text-ink-3">
                  {t("dashboard.days")}
                </span>
              </>
            }
            hint={t("dashboard.medianTakedownHint")}
          />
        </CardBody>
      </Card>

      {/* Trend gets the wide column: it is the chart a sponsor reads. */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1.55fr_1fr]">
        <Card>
          <CardHead title={t("dashboard.detectionTrend")} caption={t("dashboard.subtitle")} />
          <CardBody>
            <DetectionTrend
              data={TREND}
              locale={locale}
              detectedLabel={t("cases.detected")}
              removedLabel={t("state.resolved_removed")}
            />
          </CardBody>
        </Card>

        <Card>
          <CardHead title={t("dashboard.severityMix")} />
          <CardBody>
            <SeverityDistribution
              data={mix}
              labels={sevLabels}
              locale={locale}
              total={counts.open}
              totalLabel={t("dashboard.openCases")}
            />
          </CardBody>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1.55fr_1fr]">
        {/* Work queue preview. */}
        <Card>
          <CardHead
            title={t("dashboard.needsAttention")}
            caption={t("dashboard.needsAttentionHint")}
            trailing={
              <Link
                href={`/${locale}/console/cases`}
                className="text-[12.5px] font-medium text-accent hover:underline"
              >
                {t("common.viewAll")}
              </Link>
            }
          />
          <CardBody pad={false} className="px-2 pb-1 pt-2">
            <TableWrap>
              <thead>
                <tr>
                  <TH width="108px">{t("severity.label")}</TH>
                  <TH>{t("cases.identifier")}</TH>
                  <TH width="118px">{t("cases.tenant")}</TH>
                  <TH width="124px">{t("state.label")}</TH>
                  <TH width="64px" align="end">
                    {t("cases.age")}
                  </TH>
                </tr>
              </thead>
              <tbody>
                {attention.map((c) => {
                  const tenant = tenants.find((x) => x.id === c.tenantId)!;
                  return (
                    <tr key={c.id} className="group">
                      <TD>
                        <SeverityChip severity={c.severity} label={sevLabels[c.severity]} size="sm" />
                      </TD>
                      <TD>
                        <Link
                          href={`/${locale}/console/cases/${c.id}`}
                          className="flex flex-col gap-0.5 hover:underline"
                        >
                          <Identifier value={c.identifier} confusable={c.confusable} />
                          <span className="flex items-center gap-1.5 text-[11.5px] text-ink-3">
                            {t(`abuse.${c.abuseType}`)}
                            <MilestoneTag milestone={c.milestone} />
                          </span>
                        </Link>
                      </TD>
                      <TD>
                        <span className="flex items-center gap-1.5">
                          <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                          <span className="truncate text-[12.5px] text-ink-2">
                            {tenant.shortName}
                          </span>
                        </span>
                      </TD>
                      <TD>
                        <StateChip state={c.state} label={t(`state.${c.state}`)} />
                      </TD>
                      <TD align="end">
                        <span className="num text-[12.5px] text-ink-2">{age(c.lastSeen)}</span>
                      </TD>
                    </tr>
                  );
                })}
              </tbody>
            </TableWrap>
          </CardBody>
        </Card>

        <div className="flex flex-col gap-5">
          {/* Collection health. A source that has gone quiet is the failure
              mode that silently destroys detection coverage, so it is on the
              dashboard rather than buried in an admin screen. */}
          <Card>
            <CardHead title={t("dashboard.scanHealth")} dense />
            <CardBody className="px-4 py-3">
              <ul className="flex flex-col">
                {SOURCE_HEALTH.map((s) => (
                  <li
                    key={s.id}
                    className="flex items-center gap-2.5 border-b border-line py-2 last:border-0"
                  >
                    <span
                      aria-hidden
                      className={cn(
                        "inline-block size-1.5 shrink-0 rounded-full",
                        s.status === "available"
                          ? "bg-ok"
                          : s.status === "degraded"
                            ? "bg-med"
                            : "bg-crit",
                      )}
                    />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[12.5px] font-medium text-ink">
                        {locale === "ar" ? s.labelAr : s.label}
                      </span>
                      <span className="block truncate text-[11.5px] text-ink-3">
                        {locale === "ar" ? s.detailAr : s.detail}
                      </span>
                    </span>
                    <span
                      className={cn(
                        "shrink-0 text-[11px] font-semibold uppercase tracking-wide",
                        s.status === "available"
                          ? "text-ok"
                          : s.status === "degraded"
                            ? "text-med-ink"
                            : "text-crit-ink",
                      )}
                    >
                      {t(`health.${s.status}`)}
                    </span>
                  </li>
                ))}
              </ul>
              <Note tone="warn" >{t("health.fallbackNote")}</Note>
            </CardBody>
          </Card>

          {/* Per-tenant load. Fair scheduling is a requirement, so showing
              relative load makes starvation visible. */}
          <Card>
            <CardHead title={t("dashboard.tenantLoad")} dense />
            <CardBody className="px-4 py-3">
              <ul className="flex flex-col gap-3">
                {tenants.map((x) => {
                  const maxOpen = Math.max(...tenants.map((y) => y.openCases));
                  return (
                    <li key={x.id} className="flex flex-col gap-1.5">
                      <span className="flex items-center gap-2">
                        <TenantMark mark={x.mark} accent={x.accent} size="sm" />
                        <Link
                          href={`/${locale}/console/admin/${x.id}`}
                          className="min-w-0 flex-1 truncate text-[12.5px] font-medium text-ink hover:underline"
                        >
                          {locale === "ar" ? x.nameAr : x.name}
                        </Link>
                        {x.criticalCases > 0 ? (
                          <span className="flex items-center gap-1 text-[11px] font-semibold text-crit-ink">
                            <span aria-hidden className={cn("inline-block size-1.5 rounded-[1px]", sevFill.critical)} />
                            {fmtNum(x.criticalCases, locale)}
                          </span>
                        ) : null}
                        <span className="num shrink-0 text-[12.5px] text-ink-2">
                          {fmtNum(x.openCases, locale)}
                        </span>
                      </span>
                      <Meter value={x.openCases} max={maxOpen} tone="ink" />
                    </li>
                  );
                })}
              </ul>
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}
