import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { listReports, listTenants } from "@/lib/data";
import { fmtDate, fmtDateTime, fmtNum, fmtPct, shortHash } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  FieldLabel,
  Hash,
  Input,
  Meter,
  Note,
  SectionHead,
  Select,
  TD,
  TH,
  TableWrap,
  TenantMark,
  cn,
} from "@/components/ui/primitives";

/* Reports.
 *
 * The point the client needs to see here is that a report is an *instance*,
 * not a view: named, versioned, hash-stamped, and immutable once issued. A
 * correction is a new version and the superseded one stays retrievable, so
 * the list deliberately shows both. */

export default async function ReportsPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  const reports = listReports();
  const tenants = listTenants();
  const generating = reports.filter((r) => r.status === "generating");

  return (
    <div className="flex flex-col gap-5">
      <SectionHead
        title={t("reports.title")}
        caption={t("reports.subtitle")}
        trailing={
          <Button variant="primary" size="sm">
            {t("reports.newReport")}
          </Button>
        }
      />

      {/* Generation form. Shown inline rather than in a modal: in a demo a
          modal hides the thing it is about, and the auto-suggested name is
          part of the story. */}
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
                      "flex min-w-0 flex-1 cursor-pointer flex-col gap-0.5 rounded-[var(--radius-ctl)] border px-3 py-2",
                      i === 0 ? "border-accent bg-accent-soft/50" : "border-line bg-surface",
                    )}
                  >
                    <span className="flex items-center gap-1.5">
                      <input
                        type="radio"
                        name="mode"
                        defaultChecked={i === 0}
                        className="size-3 accent-[var(--color-accent)]"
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

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3.5">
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

      {/* In-flight generation. Report generation is asynchronous with
          visible progress; a large report never blocks a request. */}
      {generating.map((r) => (
        <Card key={r.id} className="border-accent-line bg-accent-soft/35">
          <CardBody className="flex flex-col gap-2.5 px-5 py-3.5">
            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
              <span className="ident text-[13px] font-medium text-ink">{r.name}</span>
              <span className="num text-[12.5px] text-accent-ink">
                {t("reports.progress")} {fmtPct(r.progress ?? 0, locale)}
              </span>
            </div>
            <Meter value={r.progress ?? 0} tone="accent" />
            <p className="text-[11.5px] text-ink-3">{t("reports.nameHint")}</p>
          </CardBody>
        </Card>
      ))}

      <Card>
        <CardHead title={t("reports.title")} caption={`${reports.length} ${t("common.results")}`} dense />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap>
            <thead>
              <tr>
                <TH>{t("reports.name")}</TH>
                <TH width="112px">{t("cases.tenant")}</TH>
                <TH width="120px">{t("reports.period")}</TH>
                <TH width="104px">{t("reports.mode")}</TH>
                <TH width="60px" align="center">
                  {t("reports.version")}
                </TH>
                <TH width="128px">{t("state.label")}</TH>
                <TH width="182px">{t("reports.name")}</TH>
                <TH width="96px" align="end">
                  {t("reports.formats")}
                </TH>
              </tr>
            </thead>
            <tbody>
              {reports.map((r) => {
                const tenant = tenants.find((x) => x.id === r.tenantId)!;
                return (
                  <tr key={r.id} className="transition-colors hover:bg-surface-2">
                    <TD>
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
                        {r.generatedBy} · {fmtDateTime(r.generatedAt, locale)}
                      </span>
                    </TD>
                    <TD>
                      <span className="flex items-center gap-1.5">
                        <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                        <span className="truncate text-[12px] text-ink-2">{tenant.shortName}</span>
                      </span>
                    </TD>
                    <TD>
                      <span className="num text-[11.5px] text-ink-2">
                        {fmtDate(r.periodStart, locale)} — {fmtDate(r.periodEnd, locale)}
                      </span>
                    </TD>
                    <TD>
                      <span className="text-[12px] text-ink-2">
                        {r.mode === "detailed" ? t("reports.detailed") : t("reports.executive")}
                      </span>
                    </TD>
                    <TD align="center">
                      <span className="num text-[12.5px] font-medium text-ink">v{r.version}</span>
                    </TD>
                    <TD>
                      <span
                        className={cn(
                          "inline-flex items-center rounded-[var(--radius-ctl)] border px-1.5 py-0.5 text-[11.5px] font-medium",
                          r.status === "issued"
                            ? "border-ok/30 bg-ok-soft text-ok"
                            : r.status === "generating"
                              ? "border-accent-line bg-accent-soft text-accent-ink"
                              : "border-line bg-surface-2 text-muted",
                        )}
                      >
                        {r.status === "issued"
                          ? t("reports.immutable")
                          : r.status === "generating"
                            ? t("reports.progress")
                            : t("reports.superseded")}
                      </span>
                    </TD>
                    <TD>
                      {r.status === "generating" ? (
                        <span className="text-[11.5px] text-ink-3">—</span>
                      ) : (
                        <Hash sha={r.sha256} verified />
                      )}
                    </TD>
                    <TD align="end">
                      <span className="flex flex-wrap justify-end gap-1">
                        {r.formats.map((f) => (
                          <span
                            key={f}
                            className="rounded-[2px] border border-line bg-surface-2 px-1 py-px font-mono text-[10px] font-semibold uppercase text-ink-2"
                          >
                            {f}
                          </span>
                        ))}
                      </span>
                    </TD>
                  </tr>
                );
              })}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Note tone="good">{t("reports.immutableHint")}</Note>
        <Note tone="neutral">
          {locale === "ar"
            ? "يحمل تذييل كل صفحة في ملف PDF اسم التقرير وإصداره ووقت إنشائه وبصمة محتواه."
            : "Every PDF page footer carries the report name, version, generation timestamp and content hash."}
        </Note>
      </div>
    </div>
  );
}
