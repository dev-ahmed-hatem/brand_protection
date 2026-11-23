import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { listCases, listTenants } from "@/lib/data";
import { SEVERITY_ORDER, type Case, type CaseState, type Severity } from "@/lib/types";
import { age, fmtNum } from "@/lib/format";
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
  LinkButton,
  Card,
  CardBody,
  FilterChip,
  Identifier,
  MilestoneTag,
  SectionHead,
  SeverityChip,
  StateChip,
  TenantMark,
} from "@/components/ui/primitives";
import { IconDownload, IconFilter } from "@/components/chrome/icons";

/* The case queue — the reference implementation for every table in this
 * app. Filters, sorting, page and page size all live in the URL; see
 * lib/tableState.ts for why. */

export const instant = false;

const FILTER_STATES: CaseState[] = [
  "new",
  "triaged",
  "investigating",
  "confirmed",
  "pending_approval",
  "submitted",
  "under_review",
  "resolved_removed",
];

/** Severity sorts by real rank, not alphabetically. */
const SEV_RANK: Record<Severity, number> = {
  critical: 5,
  high: 4,
  medium: 3,
  low: 2,
  informational: 1,
};

export default async function CasesPage({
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
  const base = `/${locale}/console/cases`;

  const state = readTableState(sp, {
    defaultSort: "severity",
    listKeys: ["sev", "state", "tenant"],
  });

  const tenants = await listTenants();
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, patch);

  // Filter, then sort, then page — in that order, so the page count
  // reflects the filtered set rather than the whole table.
  const filtered = (await listCases({
    severities: state.lists.sev.length ? (state.lists.sev as Severity[]) : undefined,
    states: state.lists.state.length ? (state.lists.state as CaseState[]) : undefined,
    q: state.q,
    openOnly: sp.open === "1",
  })).filter((c) => !state.lists.tenant.length || state.lists.tenant.includes(c.tenantId));

  const sorted = sortRows(filtered, state, {
    severity: (c) => SEV_RANK[c.severity],
    identifier: (c) => c.identifier,
    tenant: (c) => c.tenantId,
    state: (c) => c.state,
    detections: (c) => c.detections,
    lastSeen: (c) => new Date(c.lastSeen).getTime(),
  });

  const { rows, page, total } = paginate(sorted, state);
  const activeFilters =
    state.lists.sev.length +
    state.lists.state.length +
    state.lists.tenant.length +
    (sp.open === "1" ? 1 : 0);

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
        <Link href={`/${locale}/console/cases/${c.id}`} className="flex flex-col gap-0.5">
          <span className="group-hover:underline">
            <Identifier value={c.identifier} punycode={c.punycode} confusable={c.confusable} />
          </span>
          <span className="flex flex-wrap items-center gap-1.5 text-meta text-ink-3">
            {t(`abuse.${c.abuseType}`)}
            <span aria-hidden>·</span>
            {t(`hosting.${c.hostingState}`)}
            <MilestoneTag milestone={c.milestone} />
          </span>
        </Link>
      ),
    },
    {
      key: "ref",
      label: t("cases.reference"),
      /* Wide enough for a full reference on one line in both locales —
         Arabic runs a step larger, so 98px broke `AN-2611-0092` across two
         lines there and across two in English too. `.ident` carries
         `word-break: break-all` for hashes and URLs, which is wrong for a
         short reference, hence the nowrap on the cell. */
      width: "122px",
      hideBelow: "lg",
      cell: (c) => (
        <Link
          href={`/${locale}/console/cases/${c.id}`}
          className="ident whitespace-nowrap text-meta text-ink-2 hover:underline"
        >
          {c.ref}
        </Link>
      ),
    },
    {
      key: "tenant",
      label: t("cases.tenant"),
      sortable: true,
      width: "124px",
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
      key: "state",
      label: t("state.label"),
      sortable: true,
      width: "144px",
      cell: (c) => <StateChip state={c.state} label={t(`state.${c.state}`)} />,
    },
    {
      key: "assignee",
      label: t("cases.assignee"),
      width: "126px",
      hideBelow: "md",
      cell: (c) => (
        <span className="truncate text-body text-ink-2">
          {c.assignee ?? <span className="text-muted">{t("cases.unassigned")}</span>}
        </span>
      ),
    },
    {
      key: "detections",
      label: t("cases.detections"),
      sortable: true,
      align: "end",
      width: "82px",
      hideBelow: "md",
      cell: (c) => <span className="num text-body text-ink-2">{fmtNum(c.detections, locale)}</span>,
    },
    {
      key: "lastSeen",
      label: t("cases.age"),
      sortable: true,
      align: "end",
      width: "80px",
      cell: (c) => <span className="num text-body text-ink-2">{age(c.lastSeen)}</span>,
    },
  ];

  return (
    <>
      <SectionHead
        title={t("cases.title")}
        caption={t("cases.subtitle")}
        trailing={
          <Button size="sm">
            <IconDownload className="size-[15px]" />
            {t("common.export")}
          </Button>
        }
      />

      {/* Filter toolbar — one row above the table. */}
      <Card>
        <CardBody className="flex flex-col gap-3 px-4 py-3">
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2.5">
            <span className="flex flex-wrap items-center gap-1.5">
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
            </span>

            <span className="flex flex-wrap items-center gap-1.5">
              <span className="label me-1">{t("state.label")}</span>
              {FILTER_STATES.map((s) => (
                <FilterChip
                  key={s}
                  href={href({ state: toggleInList(state.lists.state, s), page: null })}
                  active={state.lists.state.includes(s)}
                >
                  {t(`state.${s}`)}
                </FilterChip>
              ))}
            </span>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-2.5 border-t border-border-subtle pt-3">
            <span className="flex flex-wrap items-center gap-1.5">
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
              <FilterChip
                href={href({ open: sp.open === "1" ? null : "1", page: null })}
                active={sp.open === "1"}
              >
                {t("portal.openNow")}
              </FilterChip>
            </span>

            {activeFilters > 0 ? (
              <Link
                href={base}
                className="t-fast text-body font-medium text-accent-text hover:underline"
              >
                {t("common.clearAll")} ({activeFilters})
              </Link>
            ) : null}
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
          minWidth="960px"
          emptyAction={
            activeFilters ? (
              <LinkButton href={base} size="sm" variant="subtle">
                  {t("common.clearAll")}
                </LinkButton>
            ) : undefined
          }
        />
      </Card>
    </>
  );
}
