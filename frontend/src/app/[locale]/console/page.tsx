import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import {
  caseCounts,
  detectionTrend,
  listCases,
  listTenants,
  medianTimeToRemoval,
  reviewQueue,
  severityMix,
  sourceHealth,
} from "@/lib/data";
import { age, fmtNum, sevFill } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  Chevron,
  Identifier,
  Meter,
  MilestoneTag,
  Note,
  SectionHead,
  SeverityChip,
  StatTile,
  StateChip,
  TD,
  TH,
  TableWrap,
  TenantMark,
  cn,
} from "@/components/ui/primitives";
import { DetectionTrend, SeverityDistribution } from "@/components/domain/charts";
import { Ticker } from "@/components/ui/ticker";
import type { Severity } from "@/lib/types";

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function DashboardPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  const counts = await caseCounts();
  const queue = await reviewQueue();
  const mix = await severityMix();
  const median = await medianTimeToRemoval();
  const tenants = await listTenants();
  /* Aggregated server-side: the trend over thirty days would otherwise mean
     fetching every case to count it on the client. */
  const trend = await detectionTrend();
  const sources = await sourceHealth();

  /* "Needs attention first" is deliberately not just "newest". It is the
     highest severity that has waited longest, which is the order an
     analyst should actually work. */
  const attention = (
    await listCases({
      openOnly: true,
      sort: "severity",
      severities: ["critical", "high"],
      limit: 200,
    })
  )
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
        <CardBody className="grid grid-cols-2 gap-x-6 gap-y-6 px-5 py-5 sm:gap-x-8 lg:grid-cols-4">
          <StatTile
            caption={t("dashboard.awaitingDecision")}
            value={<Ticker value={queue.total} locale={locale} />}
            hint={t("dashboard.awaitingDecisionHint")}
            tone={queue.total > 0 ? "crit" : "ok"}
            trailing={
              <Link
                href={`/${locale}/console/review`}
                className="mt-0.5 inline-flex items-center gap-1 text-body font-medium text-accent hover:underline"
              >
                {t("nav.review")}
                <Chevron size={11} />
              </Link>
            }
          />
          <StatTile
            caption={t("dashboard.openCases")}
            value={<Ticker value={counts.open} locale={locale} />}
            hint={t("dashboard.openCasesHint")}
          />
          <StatTile
            caption={t("dashboard.removedThisMonth")}
            value={<Ticker value={counts.removedThisMonth} locale={locale} />}
            hint={t("dashboard.removedHint")}
            tone="ok"
          />
          <StatTile
            caption={t("dashboard.medianTakedown")}
            value={
              <>
                <Ticker value={median} locale={locale} />
                <span className="ms-1 text-title font-normal text-ink-3">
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
              data={trend}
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
                className="text-body font-medium text-accent hover:underline"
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
                          <span className="flex items-center gap-1.5 text-meta text-ink-3">
                            {t(`abuse.${c.abuseType}`)}
                            <MilestoneTag milestone={c.milestone} />
                          </span>
                        </Link>
                      </TD>
                      <TD>
                        <span className="flex items-center gap-1.5">
                          <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                          <span className="truncate text-body text-ink-2">
                            {tenant.shortName}
                          </span>
                        </span>
                      </TD>
                      <TD>
                        <StateChip state={c.state} label={t(`state.${c.state}`)} />
                      </TD>
                      <TD align="end">
                        <span className="num text-body text-ink-2">{age(c.lastSeen)}</span>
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
                {sources.map((s) => (
                  <li
                    key={s.id}
                    className="flex items-center gap-2.5 border-b border-border py-2 last:border-0"
                  >
                    <span
                      aria-hidden
                      className={cn(
                        "inline-block size-1.5 shrink-0 rounded-full",
                        s.status === "available"
                          ? "bg-ok"
                          : s.status === "degraded"
                            ? "bg-med"
                            : s.status === "not_configured"
                              ? "bg-ink-3"
                              : "bg-crit",
                      )}
                    />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-body font-medium text-ink">
                        {locale === "ar" ? s.labelAr : s.label}
                      </span>
                      <span className="block truncate text-meta text-ink-3">
                        {locale === "ar" ? s.detailAr : s.detail}
                      </span>
                    </span>
                    <span
                      className={cn(
                        "shrink-0 text-meta font-semibold uppercase tracking-wide",
                        s.status === "available"
                          ? "text-ok-ink"
                          : s.status === "degraded"
                            ? "text-med-ink"
                            : s.status === "not_configured"
                              ? "text-ink-3"
                              : "text-crit-ink",
                      )}
                    >
                      {t(
                        s.status === "not_configured"
                          ? "common.notConfigured"
                          : `health.${s.status}`,
                      )}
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
                          className="min-w-0 flex-1 truncate text-body font-medium text-ink hover:underline"
                        >
                          {locale === "ar" ? x.nameAr : x.name}
                        </Link>
                        {x.criticalCases > 0 ? (
                          <span className="flex items-center gap-1 text-meta font-semibold text-crit-ink">
                            <span aria-hidden className={cn("inline-block size-1.5 rounded-[1px]", sevFill.critical)} />
                            {fmtNum(x.criticalCases, locale)}
                          </span>
                        ) : null}
                        <span className="num shrink-0 text-body text-ink-2">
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
