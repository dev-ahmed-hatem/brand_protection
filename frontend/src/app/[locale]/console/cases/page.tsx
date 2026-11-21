import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT, type Locale } from "@/i18n";
import { listCases, listTenants } from "@/lib/data";
import { SEVERITY_ORDER, type CaseState, type Severity } from "@/lib/types";
import { age, fmtNum } from "@/lib/format";
import {
  Card,
  CardBody,
  EmptyState,
  Identifier,
  MilestoneTag,
  SectionHead,
  SeverityChip,
  StateChip,
  TD,
  TH,
  TableWrap,
  TenantMark,
  cn,
} from "@/components/ui/primitives";

/* The case queue. Filters live in the URL rather than in client state, so a
 * filtered view is linkable — an analyst can paste "all critical cases
 * awaiting approval" into a message, and the demo needs no JavaScript for
 * its primary interaction.
 *
 * The filtered table IS this page, so there is no useful shell to stream
 * ahead of it and nothing to show in a Suspense fallback but a skeleton of
 * the whole screen. Under Cache Components that makes the route a blocking
 * render rather than a prerender. */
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

interface SearchParams {
  sev?: string;
  state?: string;
  q?: string;
  sort?: string;
  open?: string;
}

function buildHref(
  base: string,
  current: SearchParams,
  patch: Partial<Record<keyof SearchParams, string | undefined>>,
): string {
  const next = { ...current, ...patch };
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(next)) {
    if (v) qs.set(k, v);
  }
  const s = qs.toString();
  return s ? `${base}?${s}` : base;
}

/** Toggle a value in a comma-separated query parameter. */
function toggle(csv: string | undefined, value: string): string | undefined {
  const parts = csv ? csv.split(",").filter(Boolean) : [];
  const next = parts.includes(value) ? parts.filter((p) => p !== value) : [...parts, value];
  return next.length ? next.join(",") : undefined;
}

export default async function CasesPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  searchParams: Promise<SearchParams>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const sp = await searchParams;
  const t = makeT(locale);
  const base = `/${locale}/console/cases`;

  const selectedSev = (sp.sev?.split(",").filter(Boolean) ?? []) as Severity[];
  const selectedStates = (sp.state?.split(",").filter(Boolean) ?? []) as CaseState[];
  const sort = (sp.sort as "severity" | "age" | "lastSeen") ?? "severity";

  const rows = listCases({
    severities: selectedSev.length ? selectedSev : undefined,
    states: selectedStates.length ? selectedStates : undefined,
    q: sp.q,
    openOnly: sp.open === "1",
    sort,
  });

  const tenants = listTenants();
  const allCount = listCases().length;
  const hasFilters = selectedSev.length || selectedStates.length || sp.q || sp.open === "1";

  return (
    <div className="flex flex-col gap-5">
      <SectionHead
        title={t("cases.title")}
        caption={t("cases.subtitle")}
        trailing={
          <span className="text-[12.5px] text-ink-3">
            {t("common.showing")}{" "}
            <span className="num font-medium text-ink">{fmtNum(rows.length, locale)}</span>{" "}
            {t("common.of")} <span className="num">{fmtNum(allCount, locale)}</span>{" "}
            {t("common.results")}
          </span>
        }
      />

      {/* Filter bar. One row above the table, as a toolbar of toggles. */}
      <Card>
        <CardBody className="flex flex-col gap-3 px-4 py-3">
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
            <span className="flex flex-wrap items-center gap-1.5">
              <span className="label me-1">{t("severity.label")}</span>
              {SEVERITY_ORDER.map((s) => {
                const on = selectedSev.includes(s);
                return (
                  <Link
                    key={s}
                    href={buildHref(base, sp, { sev: toggle(sp.sev, s) })}
                    aria-pressed={on}
                    className={cn(
                      "rounded-[var(--radius-ctl)] border px-1.5 py-0.5 text-[12px] font-medium transition-colors",
                      on
                        ? "border-ink bg-ink text-surface"
                        : "border-line bg-surface text-ink-2 hover:border-rule hover:text-ink",
                    )}
                  >
                    {t(`severity.${s}`)}
                  </Link>
                );
              })}
            </span>

            <span className="flex flex-wrap items-center gap-1.5">
              <span className="label me-1">{t("state.label")}</span>
              {FILTER_STATES.map((s) => {
                const on = selectedStates.includes(s);
                return (
                  <Link
                    key={s}
                    href={buildHref(base, sp, { state: toggle(sp.state, s) })}
                    aria-pressed={on}
                    className={cn(
                      "rounded-[var(--radius-ctl)] border px-1.5 py-0.5 text-[12px] transition-colors",
                      on
                        ? "border-ink bg-ink text-surface"
                        : "border-line bg-surface text-ink-2 hover:border-rule hover:text-ink",
                    )}
                  >
                    {t(`state.${s}`)}
                  </Link>
                );
              })}
            </span>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-2 border-t border-line pt-2.5">
            <span className="flex flex-wrap items-center gap-1.5">
              <span className="label me-1">{t("cases.sortBy")}</span>
              {(["severity", "age", "lastSeen"] as const).map((s) => (
                <Link
                  key={s}
                  href={buildHref(base, sp, { sort: s === "severity" ? undefined : s })}
                  aria-current={sort === s}
                  className={cn(
                    "rounded-[var(--radius-ctl)] px-1.5 py-0.5 text-[12px] transition-colors",
                    sort === s ? "bg-surface-3 font-medium text-ink" : "text-ink-2 hover:text-ink",
                  )}
                >
                  {t(`cases.sort.${s}`)}
                </Link>
              ))}
              <Link
                href={buildHref(base, sp, { open: sp.open === "1" ? undefined : "1" })}
                aria-pressed={sp.open === "1"}
                className={cn(
                  "ms-2 rounded-[var(--radius-ctl)] border px-1.5 py-0.5 text-[12px] transition-colors",
                  sp.open === "1"
                    ? "border-ink bg-ink text-surface"
                    : "border-line bg-surface text-ink-2 hover:text-ink",
                )}
              >
                {t("portal.openNow")}
              </Link>
            </span>

            {hasFilters ? (
              <Link href={base} className="text-[12.5px] font-medium text-accent hover:underline">
                {t("common.clearAll")}
              </Link>
            ) : null}
          </div>
        </CardBody>
      </Card>

      <Card>
        <CardBody pad={false} className="px-2 py-2">
          {rows.length ? (
            <TableWrap className="min-w-0">
              <thead>
                <tr>
                  <TH width="96px">{t("severity.label")}</TH>
                  <TH>{t("cases.identifier")}</TH>
                  <TH width="92px">{t("cases.reference")}</TH>
                  <TH width="112px">{t("cases.tenant")}</TH>
                  <TH width="132px">{t("state.label")}</TH>
                  <TH width="118px">{t("cases.assignee")}</TH>
                  <TH width="62px" align="end">
                    {t("cases.detections")}
                  </TH>
                  <TH width="58px" align="end">
                    {t("cases.age")}
                  </TH>
                </tr>
              </thead>
              <tbody>
                {rows.map((c) => {
                  const tenant = tenants.find((x) => x.id === c.tenantId)!;
                  return (
                    <tr key={c.id} className="transition-colors hover:bg-surface-2">
                      <TD>
                        <SeverityChip severity={c.severity} label={t(`severity.${c.severity}`)} size="sm" />
                      </TD>
                      <TD>
                        <Link href={`/${locale}/console/cases/${c.id}`} className="group flex flex-col gap-0.5">
                          <span className="group-hover:underline">
                            <Identifier value={c.identifier} punycode={c.punycode} confusable={c.confusable} />
                          </span>
                          <span className="flex flex-wrap items-center gap-1.5 text-[11.5px] text-ink-3">
                            {t(`abuse.${c.abuseType}`)}
                            <span aria-hidden>·</span>
                            {t(`hosting.${c.hostingState}`)}
                            <MilestoneTag milestone={c.milestone} />
                          </span>
                        </Link>
                      </TD>
                      <TD>
                        <Link
                          href={`/${locale}/console/cases/${c.id}`}
                          className="ident text-[11.5px] text-ink-2 hover:underline"
                        >
                          {c.ref}
                        </Link>
                      </TD>
                      <TD>
                        <span className="flex items-center gap-1.5">
                          <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                          <span className="truncate text-[12px] text-ink-2">{tenant.shortName}</span>
                        </span>
                      </TD>
                      <TD>
                        <StateChip state={c.state} label={t(`state.${c.state}`)} />
                      </TD>
                      <TD>
                        <span className="truncate text-[12px] text-ink-2">
                          {c.assignee ?? (
                            <span className="text-muted">{t("cases.unassigned")}</span>
                          )}
                        </span>
                      </TD>
                      <TD align="end">
                        <span className="num text-[12px] text-ink-2">{fmtNum(c.detections, locale)}</span>
                      </TD>
                      <TD align="end">
                        <span className="num text-[12px] text-ink-2">{age(c.lastSeen)}</span>
                      </TD>
                    </tr>
                  );
                })}
              </tbody>
            </TableWrap>
          ) : (
            <EmptyState title={t("common.noResults")} hint={t("common.noResultsHint")} />
          )}
        </CardBody>
      </Card>
    </div>
  );
}
