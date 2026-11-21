import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { caseCounts, listCases, listTenants } from "@/lib/data";
import { SEVERITY_ORDER } from "@/lib/types";
import { fmtDate, fmtNum } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  FieldLabel,
  Identifier,
  MilestoneTag,
  Note,
  SectionHead,
  Select,
  SeverityChip,
  StateChip,
  StatTile,
  TD,
  TH,
  TableWrap,
  TenantMark,
} from "@/components/ui/primitives";

/* The findings database, distinct from reporting: a complete queryable
 * record with on-demand export, available at any time independently of the
 * scheduled client report (FR-FDB). */

export default async function FindingsPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  const rows = listCases({ sort: "lastSeen" });
  const counts = caseCounts();
  const tenants = listTenants();

  const bySource = (["ct", "nrd", "meta", "easm", "manual"] as const).map((s) => ({
    source: s,
    count: rows.filter((c) => c.source === s).length,
  }));

  return (
    <div className="flex flex-col gap-5">
      <SectionHead
        title={t("findings.title")}
        caption={t("findings.subtitle")}
        trailing={
          <div className="flex gap-1.5">
            <Button size="sm">{t("findings.exportSummary")}</Button>
            <Button variant="primary" size="sm">
              {t("findings.exportDetailed")}
            </Button>
          </div>
        }
      />

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-8 gap-y-6 px-5 py-5 sm:grid-cols-4 lg:grid-cols-5">
          <StatTile caption={t("common.total")} value={fmtNum(counts.total, locale)} />
          <StatTile caption={t("dashboard.openCases")} value={fmtNum(counts.open, locale)} />
          <StatTile
            caption={t("severity.critical")}
            value={fmtNum(counts.critical, locale)}
            tone={counts.critical ? "crit" : "ink"}
          />
          <StatTile
            caption={t("state.resolved_removed")}
            value={fmtNum(counts.removed, locale)}
            tone="ok"
          />
          <StatTile
            caption={t("state.closed_false_positive")}
            value={fmtNum(counts.falsePositives, locale)}
          />
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1fr_minmax(0,300px)]">
        <Card>
          <CardHead title={t("common.filters")} dense />
          <CardBody className="grid grid-cols-1 gap-4 px-5 py-4 sm:grid-cols-2 lg:grid-cols-4">
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("cases.tenant")}</FieldLabel>
              <Select
                options={[
                  { value: "", label: t("common.all") },
                  ...tenants.map((x) => ({
                    value: x.id,
                    label: locale === "ar" ? x.nameAr : x.name,
                  })),
                ]}
              />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("severity.label")}</FieldLabel>
              <Select
                options={[
                  { value: "", label: t("common.all") },
                  ...SEVERITY_ORDER.map((s) => ({ value: s, label: t(`severity.${s}`) })),
                ]}
              />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("findings.source")}</FieldLabel>
              <Select
                options={[
                  { value: "", label: t("common.all") },
                  ...bySource.map((s) => ({
                    value: s.source,
                    label: `${t(`findings.sources.${s.source}`)} (${s.count})`,
                  })),
                ]}
              />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("findings.dateRange")}</FieldLabel>
              <Select
                options={[
                  { value: "30", label: locale === "ar" ? "آخر ٣٠ يوماً" : "Last 30 days" },
                  { value: "7", label: locale === "ar" ? "آخر ٧ أيام" : "Last 7 days" },
                  { value: "90", label: locale === "ar" ? "آخر ٩٠ يوماً" : "Last 90 days" },
                  { value: "all", label: locale === "ar" ? "كل الفترات" : "All time" },
                ]}
              />
            </label>
          </CardBody>
        </Card>

        <Card>
          <CardHead title={t("findings.source")} dense />
          <CardBody className="px-4 py-3">
            <ul className="flex flex-col">
              {bySource.map((s) => (
                <li
                  key={s.source}
                  className="flex items-baseline justify-between gap-3 border-b border-line py-2 last:border-0"
                >
                  <span className="min-w-0 truncate text-[12.5px] text-ink-2">
                    {t(`findings.sources.${s.source}`)}
                  </span>
                  <span className="num shrink-0 text-[12.5px] font-medium text-ink">
                    {fmtNum(s.count, locale)}
                  </span>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHead
          title={t("findings.title")}
          caption={`${t("common.showing")} ${fmtNum(Math.min(rows.length, 40), locale)} ${t("common.of")} ${fmtNum(rows.length, locale)}`}
          dense
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap>
            <thead>
              <tr>
                <TH width="92px">{t("severity.label")}</TH>
                <TH>{t("cases.identifier")}</TH>
                <TH width="104px">{t("cases.tenant")}</TH>
                <TH width="152px">{t("abuse.label")}</TH>
                <TH width="140px">{t("findings.source")}</TH>
                <TH width="124px">{t("state.label")}</TH>
                <TH width="96px" align="end">
                  {t("cases.lastSeen")}
                </TH>
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, 40).map((c) => {
                const tenant = tenants.find((x) => x.id === c.tenantId)!;
                return (
                  <tr key={c.id} className="transition-colors hover:bg-surface-2">
                    <TD>
                      <SeverityChip severity={c.severity} label={t(`severity.${c.severity}`)} size="sm" />
                    </TD>
                    <TD>
                      <Link href={`/${locale}/console/cases/${c.id}`} className="group">
                        <span className="group-hover:underline">
                          <Identifier value={c.identifier} punycode={c.punycode} confusable={c.confusable} />
                        </span>
                      </Link>
                    </TD>
                    <TD>
                      <span className="flex items-center gap-1.5">
                        <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                        <span className="truncate text-[12px] text-ink-2">{tenant.shortName}</span>
                      </span>
                    </TD>
                    <TD>
                      <span className="flex flex-wrap items-center gap-1.5 text-[12px] text-ink-2">
                        {t(`abuse.${c.abuseType}`)}
                        <MilestoneTag milestone={c.milestone} />
                      </span>
                    </TD>
                    <TD>
                      <span className="truncate text-[12px] text-ink-3">
                        {t(`findings.sources.${c.source}`)}
                      </span>
                    </TD>
                    <TD>
                      <StateChip state={c.state} label={t(`state.${c.state}`)} />
                    </TD>
                    <TD align="end">
                      <span className="num text-[11.5px] text-ink-2">
                        {fmtDate(c.lastSeen, locale)}
                      </span>
                    </TD>
                  </tr>
                );
              })}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      <Note tone="accent">{t("findings.exportNote")}</Note>
    </div>
  );
}
