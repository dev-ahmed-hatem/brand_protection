import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { listReports, listTenants } from "@/lib/data";
import { fmtDate, fmtDateTime, fmtPct } from "@/lib/format";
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
  FieldLabel,
  FilterChip,
  Hash,
  Input,
  Meter,
  Note,
  Num,
  SectionHead,
  Select,
  TenantMark,
  cn,
} from "@/components/ui/primitives";
import type { ReportInstance } from "@/lib/types";

/* Reports.
 *
 * The point the client needs to see: a report is an *instance*, not a view —
 * named, versioned, hash-stamped, immutable once issued. A correction is a
 * new version and the superseded one stays retrievable, so the list shows
 * both. */

export const instant = false;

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

  const tenants = listTenants();
  const all = listReports();
  const generating = all.filter((r) => r.status === "generating");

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
          <span
            className={cn(
              "block text-[12.5px] font-medium",
              r.status === "superseded" ? "text-ink-3" : "text-ink",
            )}
            lang={r.language}
            dir={r.language === "ar" ? "rtl" : "ltr"}
          >
            {r.name}
          </span>
          <span className="block text-[11px] text-ink-3">
            {r.generatedBy} · <Num>{fmtDateTime(r.generatedAt, locale)}</Num>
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
            <span className="truncate text-[12px] text-ink-2">{tenant.shortName}</span>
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
        <Num className="text-[11.5px] text-ink-2">
          {fmtDate(r.periodStart, locale)} — {fmtDate(r.periodEnd, locale)}
        </Num>
      ),
    },
    {
      key: "mode",
      label: t("reports.mode"),
      sortable: true,
      width: "112px",
      hideBelow: "md",
      cell: (r) => (
        <span className="text-[12px] text-ink-2">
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
      cell: (r) => <Num className="text-[12.5px] font-medium text-ink">v{r.version}</Num>,
    },
    {
      key: "status",
      label: t("state.label"),
      sortable: true,
      width: "146px",
      cell: (r) => (
        <span
          className={cn(
            "inline-flex items-center rounded-[var(--radius-pill)] border px-2 py-0.5 text-[11.5px] font-medium",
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
      ),
    },
    {
      key: "hash",
      label: t("caseDetail.contentHash"),
      width: "186px",
      hideBelow: "lg",
      cell: (r) =>
        r.status === "generating" ? (
          <span className="text-[11.5px] text-muted">—</span>
        ) : (
          <Hash sha={r.sha256} verified />
        ),
    },
    {
      key: "formats",
      label: t("reports.formats"),
      align: "end",
      width: "108px",
      cell: (r) => (
        <span className="flex flex-wrap justify-end gap-1">
          {r.formats.map((f) => (
            <span
              key={f}
              className="rounded-[var(--radius-xs)] border border-border bg-sunken px-1 py-px font-mono text-[10px] font-semibold uppercase text-ink-2"
            >
              {f}
            </span>
          ))}
        </span>
      ),
    },
  ];

  return (
    <>
      <SectionHead
        title={t("reports.title")}
        caption={t("reports.subtitle")}
        trailing={
          <Button variant="primary" size="sm">
            {t("reports.newReport")}
          </Button>
        }
      />

      {/* Generation form, inline rather than in a modal: in a demo a modal
          hides the thing it is about, and the auto-suggested name is part of
          the story. */}
      <Card>
        <CardHead title={t("reports.newReport")} caption={t("reports.nameHint")} dense />
        <CardBody className="flex flex-col gap-4 px-5 py-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <label className="flex flex-col gap-1.5 lg:col-span-2">
              <FieldLabel>{t("reports.name")}</FieldLabel>
              <Input value="Bank Al-Noor_2026-11_v2" mono />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("cases.tenant")}</FieldLabel>
              <Select
                options={tenants.map((x) => ({
                  value: x.id,
                  label: locale === "ar" ? x.nameAr : x.name,
                }))}
              />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("reports.period")}</FieldLabel>
              <Select
                options={[
                  { value: "2026-11", label: locale === "ar" ? "نوفمبر ٢٠٢٦" : "November 2026" },
                  { value: "2026-10", label: locale === "ar" ? "أكتوبر ٢٠٢٦" : "October 2026" },
                  { value: "q4", label: locale === "ar" ? "الربع الرابع ٢٠٢٦" : "Q4 2026" },
                ]}
              />
            </label>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <fieldset className="flex flex-col gap-2 lg:col-span-2">
              <FieldLabel>{t("reports.mode")}</FieldLabel>
              <div className="flex flex-wrap gap-2">
                {(
                  [
                    ["detailed", t("reports.detailed"), t("reports.detailedHint")],
                    ["executive", t("reports.executive"), t("reports.executiveHint")],
                  ] as const
                ).map(([key, label, hint], i) => (
                  <label
                    key={key}
                    className={cn(
                      "t-fast flex min-w-0 flex-1 cursor-pointer flex-col gap-0.5 rounded-[var(--radius-sm)] border px-3 py-2",
                      i === 0
                        ? "border-accent bg-accent-subtle"
                        : "border-border bg-surface hover:border-border-strong",
                    )}
                  >
                    <span className="flex items-center gap-1.5">
                      <input
                        type="radio"
                        name="mode"
                        defaultChecked={i === 0}
                        className="size-3.5 accent-[var(--color-accent)]"
                      />
                      <span className="text-[12.5px] font-medium text-ink">{label}</span>
                    </span>
                    <span className="ps-5 text-[11.5px] leading-snug text-ink-3">{hint}</span>
                  </label>
                ))}
              </div>
            </fieldset>

            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("reports.template")}</FieldLabel>
              <Select
                options={[
                  { value: "std-detailed", label: "Operator standard — detailed (v4.1)" },
                  { value: "std-exec", label: "Operator standard — executive (v2.3)" },
                ]}
              />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("reports.language")}</FieldLabel>
              <Select
                options={[
                  { value: "en", label: "English" },
                  { value: "ar", label: "العربية" },
                ]}
              />
            </label>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border-subtle pt-4">
            <Note tone="accent">{t("reports.immutableHint")}</Note>
            <div className="flex shrink-0 gap-1.5">
              <Button size="sm">{t("common.cancel")}</Button>
              <Button variant="primary" size="sm">
                {t("common.generate")}
              </Button>
            </div>
          </div>
        </CardBody>
      </Card>

      {/* In-flight generation: asynchronous with visible progress, so a
          large report never blocks a request. */}
      {generating.map((r) => (
        <Card key={r.id} className="border-accent-border bg-accent-subtle/40">
          <CardBody className="flex flex-col gap-2.5 px-5 py-3.5">
            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
              <span className="ident text-[13px] font-medium text-ink">{r.name}</span>
              <span className="text-[12.5px] text-accent-text">
                {t("reports.progress")} <Num>{fmtPct(r.progress ?? 0, locale)}</Num>
              </span>
            </div>
            <Meter value={r.progress ?? 0} tone="accent" />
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
                  className="t-fast ms-1 text-[12.5px] font-medium text-accent-text hover:underline"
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
