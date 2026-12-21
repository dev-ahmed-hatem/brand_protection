import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { askSearch, listCases, listTenants, listUsers } from "@/lib/data";
import { can } from "@/lib/data";
import { errorMessage } from "@/lib/formResult";
import { SEVERITY_ORDER, type Case, type CaseState, type Severity } from "@/lib/types";
import { age, fmtNum, lri } from "@/lib/format";
import { exportDownloadHref, listExportJobs } from "@/lib/data";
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
  BULK_ACTIONS,
  BulkBar,
  BulkPanel,
  BulkResult,
  ExportPanel,
  ExportResult,
  SearchAnswerCard,
  SearchPanel,
  SelectCell,
  type BulkActionName,
} from "@/components/domain/bulkForms";
import { ActionLink } from "@/components/domain/formShell";
import {
  LinkButton,
  Card,
  Note,
  CardBody,
  FilterChip,
  Identifier,
  MilestoneTag,
  SectionHead,
  SeverityChip,
  StateChip,
  TenantMark,
} from "@/components/ui/primitives";
import { IconDownload, IconFilter, IconSearch } from "@/components/chrome/icons";

/* The case queue — the reference implementation for every table in this
 * app. Filters, sorting, page and page size all live in the URL; see
 * lib/tableState.ts for why.
 *
 * This slice added three things to it, and all three are the same idea: the
 * URL is the state, including the state that is usually client-side.
 *
 * **The selection is `?sel=`.** The checkbox column is a set of links that
 * toggle an id, exactly as the severity chips toggle `?sev=`. So a selection
 * is shareable — "these eleven, please" is a link — survives a reload, and
 * needs no hydration. The bulk bar appears only once something is selected,
 * because a row of disabled buttons above an empty selection is how a screen
 * teaches people its buttons are decorative.
 *
 * **A bulk press is partial by design.** `bulk_action` applies what it can
 * and names what it refused, one audit record per case (FR-CASE-08). The
 * refused cases come back *still selected*, so what remains on screen is
 * exactly what still needs dealing with, in rows showing the states that
 * refused them.
 *
 * **Export is per client and carries the filters.** The endpoint takes one
 * tenant — an export is a data-access record on one client's chain — so there
 * is no cross-tenant form of it, and the panel says which client and what
 * filters are travelling. It became a POST in this slice; see the endpoint.
 *
 * The search assistant is the fourth control and the odd one: asking is a
 * read, so it is a `method="get"` form and the question lives in the query
 * string. */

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
    listKeys: ["sev", "state", "tenant", "sel"],
  });

  const tenants = await listTenants();
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, patch);

  const query = {
    act: typeof sp.act === "string" ? sp.act : undefined,
    do: typeof sp.do === "string" ? sp.do : undefined,
    bulk: typeof sp.bulk === "string" ? sp.bulk : undefined,
    job: typeof sp.job === "string" ? sp.job : undefined,
    ask: typeof sp.ask === "string" ? sp.ask : undefined,
    question: typeof sp.question === "string" ? sp.question : "",
    st: typeof sp.st === "string" ? sp.st : "",
    error: typeof sp.error === "string" ? sp.error : undefined,
    m: typeof sp.m === "string" ? sp.m : undefined,
    mAr: typeof sp.mAr === "string" ? sp.mAr : undefined,
  };
  const error = errorMessage(locale, query, t("actions.failed"));

  /* Where a form returns to: this view with the panel and any outcome
     stripped, and the filters, sort, page and selection kept. A bulk press
     rewrites `sel` itself — it is the one action whose result *is* a
     selection. */
  const view = href({
    act: null,
    do: null,
    bulk: null,
    job: null,
    error: null,
    m: null,
    mAr: null,
  });

  const selected = state.lists.sel;

  /* A `method="get"` form replaces the entire query string with its own
     fields, so anything the view depends on has to ride along as a hidden
     input or asking a question would silently clear the filters behind the
     answer. */
  const carry: Array<[string, string]> = Object.entries(sp)
    .flatMap(([key, value]): Array<[string, string]> => {
      const one = Array.isArray(value) ? value[0] : value;
      return one && !["ask", "question", "st", "act", "do", "error", "m", "mAr"].includes(key)
        ? [[key, one]]
        : [];
    });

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

  /* ── Panels, and the data only they need ──────────────────────────────
     Each of these is fetched only when its panel is open. They are cheap,
     but they are requests, and a list screen that fetched the operator
     roster on every load to fill a picker nobody opened would be paying for
     a control that is shut. */

  const canWork = await can("case.work");
  const bulkAction =
    query.act === "bulk" && query.do && (BULK_ACTIONS as readonly string[]).includes(query.do)
      ? (query.do as BulkActionName)
      : undefined;

  const assignees = bulkAction === "assign"
    ? (await listUsers({ scope: "operator" })).map((u) => ({
        id: u.id,
        name: locale === "ar" && u.nameAr ? u.nameAr : u.name,
      }))
    : [];

  /* Only the selected cases on *this* page can be named. The rest are on
     other pages of the same filtered set and are still acted on — the panel
     says how many rather than pretending the selection is smaller. */
  const selectedOnPage = sorted.filter((c) => selected.includes(c.id));

  /* An export belongs to one client. Defaulted from the tenant filter when
     exactly one is active, which is how the control is usually reached. */
  const exportTenantId = state.lists.tenant.length === 1 ? state.lists.tenant[0] : "";
  const exportFilters = {
    severities: state.lists.sev as Severity[],
    states: state.lists.state as CaseState[],
    openOnly: sp.open === "1",
    q: state.q,
  };
  const filterSummary = [
    exportFilters.severities.length
      ? exportFilters.severities.map((x) => t(`severity.${x}`)).join(", ")
      : t("findings.exportAllSeverities"),
    exportFilters.states.length
      ? exportFilters.states.map((x) => t(`state.${x}`)).join(", ")
      : t("findings.exportAllStates"),
    exportFilters.openOnly ? t("portal.openNow") : null,
    exportFilters.q ? `"${exportFilters.q}"` : null,
  ]
    .filter(Boolean)
    .join(" · ");

  /* The queued job is read back rather than remembered: an export is
     genuinely asynchronous, so the only honest thing to show is its state
     now. */
  const job = query.job
    ? (await listExportJobs()).find((x) => x.id === query.job)
    : undefined;

  /* Asking is a read, so the question is in the URL and the answer is
     recomputed on every load — which is what makes it linkable and
     re-runnable against today's cases. */
  const asking = query.ask === "1" && Boolean(query.question) && Boolean(query.st);
  let answer: Awaited<ReturnType<typeof askSearch>> | undefined;
  let askError: string | undefined;
  if (asking) {
    try {
      answer = await askSearch(query.question, query.st);
    } catch {
      /* The assistant being unavailable is the expected failure and it is
         not the screen's: the ordinary filters above are unaffected, which
         is what the message says. */
      askError = t("search.unavailable");
    }
  }

  const columns: Array<Column<Case>> = [
    {
      /* A link drawn as a checkbox. See `SelectCell` for why it is not an
         `<input type="checkbox">`. */
      key: "select",
      label: "",
      srLabel: t("common.select"),
      width: "36px",
      cell: (c) => (
        <SelectCell
          href={href({ sel: toggleInList(selected, c.id) })}
          selected={selected.includes(c.id)}
          label={lri(t("bulk.selectRow", { ref: c.ref }))}
        />
      ),
    },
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
          <div className="flex flex-wrap items-center gap-2">
            <ActionLink href={href({ act: "ask", do: null })}>
              <IconSearch className="size-[15px]" />
              {t("search.ask")}
            </ActionLink>
            {/* A panel, not a press. An export is per client and carries the
                filters, and neither of those is something a button can ask. */}
            <ActionLink href={href({ act: "export", do: null })}>
              <IconDownload className="size-[15px]" />
              {t("common.export")}
            </ActionLink>
          </div>
        }
      />

      {/* A refusal from a one-press control has nowhere else to go. Panels
          render their own. */}
      {error && !query.act ? <Note tone="bad">{error}</Note> : null}

      {query.bulk ? (
        <BulkResult
          applied={Number(query.bulk.split(".")[0]) || 0}
          refused={Number(query.bulk.split(".")[1]) || 0}
          t={t}
          locale={locale}
          base={view}
        />
      ) : null}

      {job ? (
        <ExportResult
          job={job}
          downloadHref={exportDownloadHref(job.id)}
          t={t}
          locale={locale}
          base={view}
        />
      ) : null}

      {bulkAction ? (
        <BulkPanel
          action={bulkAction}
          caseIds={selected}
          cases={selectedOnPage}
          assignees={assignees}
          t={t}
          locale={locale}
          back={view}
          closeHref={view}
          error={error}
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

      {query.act === "ask" || asking ? (
        <SearchPanel
          question={query.question}
          tenants={tenants}
          tenantId={query.st || exportTenantId}
          hidden={carry}
          t={t}
          locale={locale}
          closeHref={view}
          error={askError}
        />
      ) : null}

      {answer ? (
        <SearchAnswerCard
          interpretation={answer.interpretation}
          filter={answer.filter}
          count={answer.count}
          t={t}
          locale={locale}
        />
      ) : null}

      {selected.length ? (
        <BulkBar
          count={selected.length}
          openHref={(action) => href({ act: "bulk", do: action })}
          clearHref={href({ sel: null })}
          canWork={canWork}
          t={t}
          locale={locale}
        />
      ) : null}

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
          rows={answer ? answer.items : rows}
          columns={columns}
          state={state}
          page={answer ? 1 : page}
          total={answer ? answer.count : total}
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
