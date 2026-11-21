import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { caseCounts, listCases, listTenants } from "@/lib/data";
import { SEVERITY_ORDER, type Case, type DetectionSource, type Severity } from "@/lib/types";
import { fmtDate, fmtNum } from "@/lib/format";
import {
  makeHref,
  paginate,
  readTableState,
  sortRows,
  toggleInList,
  type RawParams,
} from "@/lib/tableState";
import { DataTable, tableLabels, type Column } from "@/components/ui/DataTable";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  FilterChip,
  Identifier,
  MilestoneTag,
  Note,
  SectionHead,
  SeverityChip,
  StateChip,
  StatTile,
  TenantMark,
} from "@/components/ui/primitives";
import { IconDownload, IconFilter } from "@/components/chrome/icons";

/* The findings database, distinct from reporting: a complete queryable
 * record with on-demand export, available at any time independently of the
 * scheduled client report (FR-FDB). */

export const instant = false;

const SEV_RANK: Record<Severity, number> = {
  critical: 5,
  high: 4,
  medium: 3,
  low: 2,
  informational: 1,
};

const SOURCES: DetectionSource[] = ["ct", "nrd", "meta", "easm", "manual"];

export default async function FindingsPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  searchParams: Promise<RawParams>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const sp = await searchParams;
  const t = makeT(locale);
  const base = `/${locale}/console/findings`;

  const state = readTableState(sp, {
    defaultSort: "lastSeen",
    listKeys: ["sev", "src", "tenant"],
  });
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, patch);

  const counts = caseCounts();
  const tenants = listTenants();
  const all = listCases();

  const filtered = all
    .filter((c) => !state.lists.sev.length || state.lists.sev.includes(c.severity))
    .filter((c) => !state.lists.src.length || state.lists.src.includes(c.source))
    .filter((c) => !state.lists.tenant.length || state.lists.tenant.includes(c.tenantId));

  const sorted = sortRows(filtered, state, {
    severity: (c) => SEV_RANK[c.severity],
    identifier: (c) => c.identifier,
    tenant: (c) => c.tenantId,
    abuse: (c) => c.abuseType,
    source: (c) => c.source,
    state: (c) => c.state,
    lastSeen: (c) => new Date(c.lastSeen).getTime(),
  });

  const { rows, page, total } = paginate(sorted, state);
  const activeFilters =
    state.lists.sev.length + state.lists.src.length + state.lists.tenant.length;

  /** Source counts are computed over the whole table, not the filtered set,
   *  so the numbers on the chips do not move as you filter. */
  const bySource = SOURCES.map((s) => ({ source: s, count: all.filter((c) => c.source === s).length }));

  const columns: Array<Column<Case>> = [
    {
      key: "severity",
      label: t("severity.label"),
      sortable: true,
      width: "112px",
      cell: (c) => (
        <SeverityChip severity={c.severity} label={t(`severity.${c.severity}`)} size="sm" />
      ),
    },
    {
      key: "identifier",
      label: t("cases.identifier"),
      sortable: true,
      cell: (c) => (
        <Link href={`/${locale}/console/cases/${c.id}`} className="group-hover:underline">
          <Identifier value={c.identifier} punycode={c.punycode} confusable={c.confusable} />
        </Link>
      ),
    },
    {
      key: "tenant",
      label: t("cases.tenant"),
      sortable: true,
      width: "116px",
      cell: (c) => {
        const tenant = tenants.find((x) => x.id === c.tenantId)!;
        return (
          <span className="flex items-center gap-1.5">
            <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
            <span className="truncate text-[12px] text-ink-2">{tenant.shortName}</span>
          </span>
        );
      },
    },
    {
      key: "abuse",
      label: t("abuse.label"),
      sortable: true,
      width: "164px",
      cell: (c) => (
        <span className="flex flex-wrap items-center gap-1.5 text-[12px] text-ink-2">
          {t(`abuse.${c.abuseType}`)}
          <MilestoneTag milestone={c.milestone} />
        </span>
      ),
    },
    {
      key: "source",
      label: t("findings.source"),
      sortable: true,
      width: "150px",
      hideBelow: "lg",
      cell: (c) => (
        <span className="truncate text-[12px] text-ink-3">{t(`findings.sources.${c.source}`)}</span>
      ),
    },
    {
      key: "state",
      label: t("state.label"),
      sortable: true,
      width: "140px",
      cell: (c) => <StateChip state={c.state} label={t(`state.${c.state}`)} />,
    },
    {
      key: "lastSeen",
      label: t("cases.lastSeen"),
      sortable: true,
      align: "end",
      width: "104px",
      cell: (c) => <span className="num text-[11.5px] text-ink-2">{fmtDate(c.lastSeen, locale)}</span>,
    },
  ];

  return (
    <>
      <SectionHead
        title={t("findings.title")}
        caption={t("findings.subtitle")}
        trailing={
          <div className="flex gap-1.5">
            <Button size="sm">{t("findings.exportSummary")}</Button>
            <Button variant="primary" size="sm">
              <IconDownload className="size-[15px]" />
              {t("findings.exportDetailed")}
            </Button>
          </div>
        }
      />

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-8 gap-y-6 px-5 py-5 sm:grid-cols-3 lg:grid-cols-5">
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

      <Card>
        <CardHead
          title={t("common.filters")}
          dense
          trailing={
            activeFilters ? (
              <Link
                href={base}
                className="t-fast text-[12.5px] font-medium text-accent-text hover:underline"
              >
                {t("common.clearAll")} ({activeFilters})
              </Link>
            ) : null
          }
        />
        <CardBody className="flex flex-col gap-3 px-4 py-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="label me-1 inline-flex items-center gap-1.5">
              <IconFilter className="size-3.5" />
              {t("severity.label")}
            </span>
            {SEVERITY_ORDER.map((s) => (
              <FilterChip
                key={s}
                href={href({ sev: toggleInList(state.lists.sev, s), page: null })}
                active={state.lists.sev.includes(s)}
              >
                {t(`severity.${s}`)}
              </FilterChip>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-1.5 border-t border-border-subtle pt-3">
            <span className="label me-1">{t("findings.source")}</span>
            {bySource.map((s) => (
              <FilterChip
                key={s.source}
                href={href({ src: toggleInList(state.lists.src, s.source), page: null })}
                active={state.lists.src.includes(s.source)}
                count={s.count}
              >
                {t(`findings.sources.${s.source}`)}
              </FilterChip>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-1.5 border-t border-border-subtle pt-3">
            <span className="label me-1">{t("cases.tenant")}</span>
            {tenants.map((x) => (
              <FilterChip
                key={x.id}
                href={href({ tenant: toggleInList(state.lists.tenant, x.id), page: null })}
                active={state.lists.tenant.includes(x.id)}
              >
                {x.shortName}
              </FilterChip>
            ))}
          </div>
        </CardBody>
      </Card>

      <Card>
        <DataTable
          rows={rows}
          columns={columns}
          state={state}
          page={page}
          total={total}
          href={href}
          labels={tableLabels(t)}
          rowKey={(c) => c.id}
          minWidth="980px"
          emptyAction={
            activeFilters ? (
              <Link href={base}>
                <Button size="sm" variant="subtle">
                  {t("common.clearAll")}
                </Button>
              </Link>
            ) : undefined
          }
        />
      </Card>

      <Note tone="accent">{t("findings.exportNote")}</Note>
    </>
  );
}
