import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import {
  can,
  getReport,
  listReportTemplates,
  listReports,
  listTenants,
  reportDownloadHref,
} from "@/lib/data";
import { errorMessage } from "@/lib/formResult";
import { fmtDate, fmtDateTime, fmtPct, lri } from "@/lib/format";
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
  Card,
  CardBody,
  CardHead,
  cn,
  DateText,
  FilterChip,
  Hash,
  Meter,
  Note,
  Num,
  SectionHead,
  TenantMark,
} from "@/components/ui/primitives";
import { GenerateReportForm, ReportDetailPanel } from "@/components/domain/reportForms";
import type { ReportInstance } from "@/lib/types";

/* Reports.
 *
 * The point the client needs to see: a report is an *instance*, not a view —
 * named, versioned, hash-stamped, immutable once issued. A correction is a
 * new version and the superseded one stays retrievable, so the list shows
 * both.
 *
 * Nothing on this screen edits a report, because nothing can. The three
 * things it does are generate one, download its files, and send it; and
 * sending is once, which is why the control for it lives in the detail panel
 * next to the record of whether it already went out.
 *
 * `?act=report&id=<report>` opens that panel. It is a second read rather
 * than a row expansion: the artefact hashes, byte sizes and version chain
 * are what a download and an audit question are answered from, and there is
 * no room for them on forty rows.
 */

export const instant = false;

/** The previous whole month, as two ISO dates.
 *
 * The default period on the generation form, because that is what a monthly
 * report covers. A default and nothing more — both dates are editable and
 * the server validates the pair, so this decides nothing. The server has the
 * same window as `monthly_report_window()`; neither consults the other,
 * which is fine for a pre-filled field and would not be for a rule. */
function previousMonth(): { start: string; end: string } {
  const now = new Date();
  const firstOfThis = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1);
  const end = new Date(firstOfThis - 86_400_000);
  const start = new Date(Date.UTC(end.getUTCFullYear(), end.getUTCMonth(), 1));
  const iso = (d: Date) => d.toISOString().slice(0, 10);
  return { start: iso(start), end: iso(end) };
}

export default async function ReportsPage({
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
  const base = `/${locale}/console/reports`;

  const state = readTableState(sp, { defaultSort: "generated", listKeys: ["tenant", "st"] });
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, patch);

  const query = {
    act: typeof sp.act === "string" ? sp.act : undefined,
    id: typeof sp.id === "string" ? sp.id : undefined,
    error: typeof sp.error === "string" ? sp.error : undefined,
    m: typeof sp.m === "string" ? sp.m : undefined,
    mAr: typeof sp.mAr === "string" ? sp.mAr : undefined,
  };

  const tenants = await listTenants();
  const all = await listReports();
  const templates = await listReportTemplates();
  const generating = all.filter((r) => r.status === "generating");

  /* `report.publish` is super_admin and operator_admin. An analyst or an
     approver reads this screen and generates from it — `report.generate` is
     every operator role — so the send control is drawn for them with the
     capability named rather than silently missing. The endpoint refuses the
     post whatever was drawn (FR-RBAC-02). */
  const canPublish = await can("report.publish");

  /* The URL with the panel and any refusal stripped: where a form returns
     to, and what Close goes back to. The filters and sort survive, because
     on this table they are the view. */
  const view = href({ act: null, id: null, error: null, m: null, mAr: null });
  const error = errorMessage(locale, query, t("actions.failed"));

  const open =
    query.act === "report" && query.id ? await getReport(query.id) : undefined;

  const filtered = all
    .filter((r) => !state.lists.tenant.length || state.lists.tenant.includes(r.tenantId))
    .filter((r) => !state.lists.st.length || state.lists.st.includes(r.status));

  const sorted = sortRows(filtered, state, {
    name: (r) => r.name,
    tenant: (r) => r.tenantId,
    period: (r) => r.periodStart,
    mode: (r) => r.mode,
    version: (r) => r.version,
    status: (r) => r.status,
    generated: (r) => new Date(r.generatedAt).getTime(),
  });

  const { rows, page, total } = paginate(sorted, state);
  const activeFilters = state.lists.tenant.length + state.lists.st.length;

  const columns: Array<Column<ReportInstance>> = [
    {
      key: "name",
      label: t("reports.name"),
      sortable: true,
      cell: (r) => (
        <>
          {/* The name opens the report, because the name is its identity:
              everything the panel shows is about this named report across
              its versions. */}
          <Link
            href={href({ act: "report", id: r.id })}
            className={cn(
              "block text-body font-medium hover:underline",
              r.status === "superseded" ? "text-ink-3" : "text-ink",
            )}
            lang={r.language}
            dir={r.language === "ar" ? "rtl" : "ltr"}
          >
            {r.name}
          </Link>
          <span className="block text-meta text-ink-3">
            {r.generatedBy} · <DateText>{fmtDateTime(r.generatedAt, locale)}</DateText>
          </span>
        </>
      ),
    },
    {
      key: "tenant",
      label: t("cases.tenant"),
      sortable: true,
      width: "118px",
      cell: (r) => {
        const tenant = tenants.find((x) => x.id === r.tenantId)!;
        return (
          <span className="flex items-center gap-1.5">
            <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
            <span className="truncate text-body text-ink-2">{tenant.shortName}</span>
          </span>
        );
      },
    },
    {
      key: "period",
      label: t("reports.period"),
      sortable: true,
      width: "150px",
      hideBelow: "lg",
      cell: (r) => (
        <DateText className="text-meta text-ink-2">
          {fmtDate(r.periodStart, locale)} — {fmtDate(r.periodEnd, locale)}
        </DateText>
      ),
    },
    {
      key: "mode",
      label: t("reports.mode"),
      sortable: true,
      width: "112px",
      hideBelow: "md",
      cell: (r) => (
        <span className="text-body text-ink-2">
          {r.mode === "detailed" ? t("reports.detailed") : t("reports.executive")}
        </span>
      ),
    },
    {
      key: "version",
      label: t("reports.version"),
      sortable: true,
      align: "center",
      width: "72px",
      cell: (r) => <Num className="text-body font-medium text-ink">v{r.version}</Num>,
    },
    {
      key: "status",
      label: t("state.label"),
      sortable: true,
      width: "158px",
      cell: (r) => (
        <span className="flex min-w-0 flex-col gap-1">
          <span
            className={cn(
              "inline-flex w-fit items-center rounded-pill border px-2 py-0.5 text-meta font-medium",
              r.status === "issued"
                ? "border-ok/25 bg-ok-subtle text-ok-ink"
                : r.status === "generating"
                  ? "border-accent-border bg-accent-subtle text-accent-text"
                  : "border-border-subtle bg-sunken text-muted",
            )}
          >
            {r.status === "issued"
              ? t("reports.immutable")
              : r.status === "generating"
                ? t("reports.progress")
                : t("reports.superseded")}
          </span>
          {/* Whether it was sent, on the same line as whether it was issued.
              The two are separate facts and the second is the one a client
              asks about. */}
          {r.deliveryStatus === "failed" ? (
            <span className="text-meta text-crit-ink">{t("reports.deliveryFailed")}</span>
          ) : r.publishedAt ? (
            <DateText className="text-meta text-ink-3">
              {t("reports.sent")} {fmtDate(r.publishedAt, locale)}
            </DateText>
          ) : r.status === "issued" ? (
            <span className="text-meta text-ink-3">{t("reports.notSent")}</span>
          ) : null}
        </span>
      ),
    },
    {
      key: "hash",
      label: t("caseDetail.contentHash"),
      width: "186px",
      hideBelow: "lg",
      cell: (r) =>
        r.status === "generating" ? (
          <span className="text-meta text-muted">—</span>
        ) : (
          /* FR-CAP-03 — the tick is a claim about the evidence the report
             cites, not decoration, so a report whose evidence no longer
             verifies does not get one. */
          <span className="flex min-w-0 flex-col gap-0.5">
            <Hash sha={r.sha256} verified={r.evidenceVerified} />
            {r.evidenceVerified ? null : (
              <span className="text-meta text-crit-ink">
                {t("reports.evidenceUnverifiedShort")}
              </span>
            )}
          </span>
        ),
    },
    {
      key: "formats",
      label: t("reports.formats"),
      align: "end",
      width: "118px",
      cell: (r) => (
        <span className="flex flex-wrap justify-end gap-1">
          {r.formats.map((f) => (
            /* A link, not a button: the response is a file. The endpoint
               re-verifies the artefact against the hash it was issued with
               before serving it, so a download that works is itself a
               statement that the file is the one that was issued. */
            <a
              key={f}
              href={reportDownloadHref(r.id, f)}
              download
              title={lri(`${t("common.download")} ${f.toUpperCase()}`)}
              className="t-fast inline-flex min-h-6 min-w-6 items-center justify-center rounded-xs border border-border bg-sunken px-1.5 font-mono text-micro font-semibold uppercase text-ink-2 hover:border-accent hover:bg-accent-subtle hover:text-accent-text"
            >
              {f}
            </a>
          ))}
        </span>
      ),
    },
  ];

  return (
    <>
      <SectionHead title={t("reports.title")} caption={t("reports.subtitle")} />

      {open ? (
        <ReportDetailPanel
          report={open}
          tenant={tenants.find((x) => x.id === open.tenantId)}
          t={t}
          locale={locale}
          back={view}
          closeHref={view}
          error={query.id === open.id ? error : undefined}
          canPublish={canPublish}
        />
      ) : null}
      {error && !open && query.act !== "generate" ? <Note tone="bad">{error}</Note> : null}

      <GenerateReportForm
        tenants={tenants}
        reports={all}
        templates={templates}
        period={previousMonth()}
        t={t}
        locale={locale}
        back={view}
        error={query.act === "generate" ? error : undefined}
      />

      {/* In-flight generation: asynchronous with visible progress, so a
          large report never blocks a request. */}
      {generating.map((r) => (
        <Card key={r.id} className="border-accent-border bg-accent-subtle/40">
          <CardBody className="flex flex-col gap-2.5 px-5 py-3.5">
            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
              <span className="ident text-ui font-medium text-ink">{r.name}</span>
              <span className="text-body text-accent-text">
                {/* `progress` is 0-100, and both of these take a different
                    scale: `fmtPct` a fraction, `Meter` a value against an
                    explicit max. Neither default was right. */}
                {t("reports.progress")} <Num>{fmtPct((r.progress ?? 0) / 100, locale)}</Num>
              </span>
            </div>
            <Meter value={r.progress ?? 0} max={100} tone="accent" />
          </CardBody>
        </Card>
      ))}

      <Card>
        <CardHead
          title={t("reports.title")}
          dense
          trailing={
            <div className="flex flex-wrap items-center gap-1.5">
              {(["issued", "superseded"] as const).map((s) => (
                <FilterChip
                  key={s}
                  href={href({ st: toggleInList(state.lists.st, s), page: null })}
                  active={state.lists.st.includes(s)}
                >
                  {s === "issued" ? t("reports.issued") : t("reports.superseded")}
                </FilterChip>
              ))}
              {tenants.map((x) => (
                <FilterChip
                  key={x.id}
                  href={href({ tenant: toggleInList(state.lists.tenant, x.id), page: null })}
                  active={state.lists.tenant.includes(x.id)}
                >
                  {x.shortName}
                </FilterChip>
              ))}
              {activeFilters ? (
                <Link
                  href={base}
                  className="t-fast ms-1 text-body font-medium text-accent-text hover:underline"
                >
                  {t("common.clearAll")}
                </Link>
              ) : null}
            </div>
          }
        />
        <DataTable
          rows={rows}
          columns={columns}
          state={state}
          page={page}
          total={total}
          href={href}
          labels={tableLabels(t)}
          rowKey={(r) => r.id}
          minWidth="1120px"
        />
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Note tone="good">{t("reports.immutableHint")}</Note>
        <Note tone="neutral">
          {locale === "ar"
            ? "يحمل تذييل كل صفحة في ملف PDF اسم التقرير وإصداره ووقت إنشائه وبصمة محتواه."
            : "Every PDF page footer carries the report name, version, generation timestamp and content hash."}
        </Note>
      </div>
    </>
  );
}
