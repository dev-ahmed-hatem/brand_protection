import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import {
  caseCounts,
  exportDownloadHref,
  listCases,
  listExportJobs,
  listTenants,
} from "@/lib/data";
import { errorMessage } from "@/lib/formResult";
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
import { ExportPanel, ExportResult } from "@/components/domain/bulkForms";
import { ActionLink } from "@/components/domain/formShell";
import {
  LinkButton,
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
 * scheduled client report (FR-FDB).
 *
 * The two export buttons were inert until this slice, and deliberately so:
 * `GET /findings/export` queued a job, so pointing an `<a href>` at it meant
 * a prefetch, a crawler or a double-click creating export jobs nobody asked
 * for. It is a POST now, and the two buttons became one panel — because the
 * endpoint needs a client, the summary/detailed choice is one field rather
 * than two controls, and the filters have to travel so that the file matches
 * the screen it was taken from. */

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

  const query = {
    act: typeof sp.act === "string" ? sp.act : undefined,
    job: typeof sp.job === "string" ? sp.job : undefined,
    error: typeof sp.error === "string" ? sp.error : undefined,
    m: typeof sp.m === "string" ? sp.m : undefined,
    mAr: typeof sp.mAr === "string" ? sp.mAr : undefined,
  };
  const error = errorMessage(locale, query, t("actions.failed"));
  const view = href({ act: null, job: null, error: null, m: null, mAr: null });

  const counts = await caseCounts();
  const tenants = await listTenants();
  const all = await listCases();

  /* An export belongs to one client — it is a data-access record on that
     client's chain — so the picker defaults to the tenant filter only when
     exactly one is active, and the panel refuses rather than guessing when
     none is. */
  const exportTenantId = state.lists.tenant.length === 1 ? state.lists.tenant[0] : "";

  /* The source filter does not travel. `perform_export` reads severities,
     states, `openOnly` and `q` from the stored filter and knows nothing
     about a detection source, so sending one would be a field the worker
     silently drops — which is the bug this slice fixed in the other
     direction. The summary below says what is actually going. */
  const exportFilters = {
    severities: state.lists.sev as Severity[],
    states: [] as never[],
    openOnly: false,
    q: state.q,
  };
  const filterSummary = [
    exportFilters.severities.length
      ? exportFilters.severities.map((x) => t(`severity.${x}`)).join(", ")
      : t("findings.exportAllSeverities"),
    exportFilters.q ? `"${exportFilters.q}"` : null,
    state.lists.src.length ? t("findings.exportSourceIgnored") : null,
  ]
    .filter(Boolean)
    .join(" · ");

  const job = query.job
    ? (await listExportJobs()).find((x) => x.id === query.job)
    : undefined;

  const filtered = all
    .filter((c) => !state.lists.sev.length || state.lists.sev.includes(c.severity))
    .filter((c) => !state.lists.src.length || state.lists.src.includes(c.source))
    .filter((c) => !state.lists.tenant.length || state.lists.tenant.includes(c.tenantId));

  const sorted = sortRows(filtered, state, {
    severity: (c) => SEV_RANK[c.severity],
    identifier: (c) => c.identifier,
    tenant: (c) => c.tenantId,
    abuse: (c) => c.abuseType,
    platform: (c) => c.platform,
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
            <span className="truncate text-body text-ink-2">{tenant.shortName}</span>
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
        <span className="flex flex-wrap items-center gap-1.5 text-body text-ink-2">
          {t(`abuse.${c.abuseType}`)}
          <MilestoneTag milestone={c.milestone} />
        </span>
      ),
    },
    {
      key: "platform",
      label: t("platforms.label"),
      sortable: true,
      width: "128px",
      hideBelow: "md",
      /* "Domain" rather than a blank cell for a domain finding. An empty cell
         in a channel column reads as missing data, where the fact is that the
         identifier *is* the address and there is nothing to qualify. */
      cell: (c) => (
        <span className="truncate text-body text-ink-3">
          {c.platform ? t(`platforms.${c.platform}`) : t("platforms.none")}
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
        <span className="truncate text-body text-ink-3">{t(`findings.sources.${c.source}`)}</span>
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
      cell: (c) => <span className="date text-meta text-ink-2">{fmtDate(c.lastSeen, locale)}</span>,
    },
  ];

  return (
    <>
      <SectionHead
        title={t("findings.title")}
        caption={t("findings.subtitle")}
        trailing={
          /* One control, not two. The endpoint needs a client and the
             summary/detailed choice is one field of the same form — two
             buttons would have been two ways into the same panel. */
          <ActionLink href={href({ act: "export" })} variant="primary">
            <IconDownload className="size-[15px]" />
            {t("common.export")}
          </ActionLink>
        }
      />

      {error && !query.act ? <Note tone="bad">{error}</Note> : null}

      {job ? (
        <ExportResult
          job={job}
          downloadHref={exportDownloadHref(job.id)}
          t={t}
          locale={locale}
          base={view}
        />
      ) : null}

      {query.act === "export" ? (
        <ExportPanel
          tenants={tenants}
          defaultTenantId={exportTenantId}
          defaultKind="detailed"
          filters={exportFilters}
          filterSummary={filterSummary}
          t={t}
          locale={locale}
          back={view}
          closeHref={view}
          error={error}
        />
      ) : null}

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-6 gap-y-6 px-5 py-5 sm:grid-cols-3 sm:gap-x-8 lg:grid-cols-5">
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
                className="t-fast text-body font-medium text-accent-text hover:underline"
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
              <LinkButton href={base} size="sm" variant="subtle">
                  {t("common.clearAll")}
                </LinkButton>
            ) : undefined
          }
        />
      </Card>

      <Note tone="accent">{t("findings.exportNote")}</Note>
    </>
  );
}
