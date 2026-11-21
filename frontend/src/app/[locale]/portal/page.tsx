import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { caseCounts, listReports, portalCases, portalTenantId, severityMix } from "@/lib/data";
import { TREND } from "@/lib/mock/ops";
import { tenantById } from "@/lib/mock/tenants";
import { age, fmtDate, fmtNum } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  Identifier,
  Note,
  SectionHead,
  SeverityChip,
  StateChip,
  StatTile,
  TD,
  TH,
  TableWrap,
} from "@/components/ui/primitives";
import { DetectionTrend, SeverityDistribution } from "@/components/domain/charts";
import type { Severity } from "@/lib/types";

/* Tenant dashboard.
 *
 * Written for a reader who is not a security analyst: outcomes first (what
 * has been removed, what we are working on), the queue second, and no
 * operator-internal vocabulary — no agent audit, no provider correspondence,
 * no internal comments. */

export default async function PortalDashboard({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  const tenant = tenantById(portalTenantId);
  const counts = caseCounts(portalTenantId);
  const mix = severityMix(portalTenantId);
  const open = portalCases({ openOnly: true, sort: "severity" }).slice(0, 7);
  const reports = listReports(portalTenantId).filter((r) => r.status === "issued");
  const latest = reports[0];

  const sevLabels = {
    critical: t("severity.critical"),
    high: t("severity.high"),
    medium: t("severity.medium"),
    low: t("severity.low"),
    informational: t("severity.informational"),
  } as Record<Severity, string>;

  return (
    <div className="flex flex-col gap-6">
      <SectionHead title={t("portal.title")} caption={t("portal.subtitle")} />

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-8 gap-y-6 px-5 py-5 lg:grid-cols-4">
          <StatTile
            caption={t("portal.openNow")}
            value={fmtNum(counts.open, locale)}
            hint={
              counts.critical
                ? `${fmtNum(counts.critical, locale)} ${t("severity.critical").toLowerCase()}`
                : undefined
            }
            tone={counts.critical ? "crit" : "ink"}
          />
          <StatTile
            caption={t("portal.removedTotal")}
            value={fmtNum(tenant.removedTotal, locale)}
            hint={t("dashboard.removedHint")}
            tone="ok"
          />
          <StatTile
            caption={t("portal.protectedAssets")}
            value={fmtNum(tenant.monitoredAssets, locale)}
            hint={t("admin.cadence") + ": " + t(`admin.${tenant.cadence}`)}
          />
          <StatTile
            caption={t("portal.latestReport")}
            value={latest ? `v${latest.version}` : "—"}
            hint={latest ? fmtDate(latest.generatedAt, locale) : undefined}
            trailing={
              latest ? (
                <Link
                  href={`/${locale}/portal/reports`}
                  className="mt-0.5 text-[12.5px] font-medium text-accent hover:underline"
                >
                  {t("common.download")}
                </Link>
              ) : undefined
            }
          />
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1.5fr_1fr]">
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
              totalLabel={t("portal.openNow")}
            />
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHead
          title={t("portal.yourCases")}
          caption={t("portal.whatWeDid")}
          trailing={
            <Link
              href={`/${locale}/portal/cases`}
              className="text-[12.5px] font-medium text-accent hover:underline"
            >
              {t("common.viewAll")}
            </Link>
          }
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap>
            <thead>
              <tr>
                <TH width="104px">{t("severity.label")}</TH>
                <TH>{t("cases.identifier")}</TH>
                <TH width="168px">{t("abuse.label")}</TH>
                <TH width="138px">{t("state.label")}</TH>
                <TH width="86px" align="end">
                  {t("cases.detected")}
                </TH>
              </tr>
            </thead>
            <tbody>
              {open.map((c) => (
                <tr key={c.id} className="transition-colors hover:bg-surface-2">
                  <TD>
                    <SeverityChip severity={c.severity} label={sevLabels[c.severity]} size="sm" />
                  </TD>
                  <TD>
                    <Link href={`/${locale}/portal/cases/${c.id}`} className="group">
                      <span className="group-hover:underline">
                        <Identifier value={c.identifier} punycode={c.punycode} confusable={c.confusable} />
                      </span>
                    </Link>
                  </TD>
                  <TD>
                    <span className="text-[12px] text-ink-2">{t(`abuse.${c.abuseType}`)}</span>
                  </TD>
                  <TD>
                    <StateChip state={c.state} label={t(`state.${c.state}`)} />
                  </TD>
                  <TD align="end">
                    <span className="num text-[12px] text-ink-2">{age(c.firstDetected)}</span>
                  </TD>
                </tr>
              ))}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <CardHead title={t("portal.assetInventory")} caption={t("portal.assetInventorySubtitle")} dense />
          <CardBody className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
            <p className="text-[13px] text-ink-2">
              {locale === "ar"
                ? "أصول في انتظار التصنيف من جانبكم."
                : "Assets awaiting your classification."}
            </p>
            <Link href={`/${locale}/portal/assets`}>
              <Button size="sm" variant="primary">
                {t("portal.classify")}
              </Button>
            </Link>
          </CardBody>
        </Card>

        <Note tone="neutral">{t("portal.evidenceNote")}</Note>
      </div>
    </div>
  );
}
