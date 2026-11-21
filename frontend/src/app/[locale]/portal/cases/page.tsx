import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { portalCases } from "@/lib/data";
import { age, fmtDate, fmtNum } from "@/lib/format";
import { OPEN_STATES, SEVERITY_ORDER, type Case, type Severity } from "@/lib/types";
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
  CardHead,
  FilterChip,
  Identifier,
  Note,
  SectionHead,
  SeverityChip,
  StateChip,
} from "@/components/ui/primitives";

export const instant = false;

const SEV_RANK: Record<Severity, number> = {
  critical: 5,
  high: 4,
  medium: 3,
  low: 2,
  informational: 1,
};

export default async function PortalCasesPage({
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
  const base = `/${locale}/portal/cases`;

  const state = readTableState(sp, { defaultSort: "severity", listKeys: ["sev"] });
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, patch);

  const all = portalCases();
  const openCount = all.filter((c) => OPEN_STATES.includes(c.state)).length;
  const closedCount = all.length - openCount;

  // `view` splits open from resolved. Defaults to open, which is what a
  // tenant user is almost always here for.
  const view = sp.view === "closed" ? "closed" : "open";
  const scoped = all.filter((c) =>
    view === "open" ? OPEN_STATES.includes(c.state) : !OPEN_STATES.includes(c.state),
  );

  const filtered = scoped.filter(
    (c) => !state.lists.sev.length || state.lists.sev.includes(c.severity),
  );

  const sorted = sortRows(filtered, state, {
    severity: (c) => SEV_RANK[c.severity],
    identifier: (c) => c.identifier,
    abuse: (c) => c.abuseType,
    state: (c) => c.state,
    detected: (c) => new Date(c.firstDetected).getTime(),
    lastSeen: (c) => new Date(c.lastSeen).getTime(),
  });

  const { rows, page, total } = paginate(sorted, state);

  const columns: Array<Column<Case>> = [
    {
      key: "severity",
      label: t("severity.label"),
      sortable: true,
      width: "116px",
      cell: (c) => (
        <SeverityChip severity={c.severity} label={t(`severity.${c.severity}`)} size="sm" />
      ),
    },
    {
      key: "identifier",
      label: t("cases.identifier"),
      sortable: true,
      cell: (c) => (
        <Link href={`/${locale}/portal/cases/${c.id}`} className="group-hover:underline">
          <Identifier value={c.identifier} punycode={c.punycode} confusable={c.confusable} />
        </Link>
      ),
    },
    {
      key: "abuse",
      label: t("abuse.label"),
      sortable: true,
      width: "176px",
      cell: (c) => <span className="text-[12px] text-ink-2">{t(`abuse.${c.abuseType}`)}</span>,
    },
    {
      key: "state",
      label: t("state.label"),
      sortable: true,
      width: "150px",
      cell: (c) => <StateChip state={c.state} label={t(`state.${c.state}`)} />,
    },
    {
      key: "detected",
      label: t("cases.detected"),
      sortable: true,
      align: "end",
      width: "108px",
      hideBelow: "sm",
      cell: (c) => (
        <span className="num text-[11.5px] text-ink-2">{fmtDate(c.firstDetected, locale)}</span>
      ),
    },
    {
      key: "lastSeen",
      label: t("cases.lastSeen"),
      sortable: true,
      align: "end",
      width: "88px",
      cell: (c) => <span className="num text-[12px] text-ink-3">{age(c.lastSeen)}</span>,
    },
  ];

  return (
    <>
      <SectionHead title={t("portal.yourCases")} caption={t("cases.subtitle")} />

      <Card>
        <CardHead
          dense
          title={
            <span className="flex items-center gap-1.5">
              <FilterChip
                href={href({ view: null, page: null })}
                active={view === "open"}
                count={openCount}
              >
                {t("portal.openNow")}
              </FilterChip>
              <FilterChip
                href={href({ view: "closed", page: null })}
                active={view === "closed"}
                count={closedCount}
              >
                {t("state.resolved_removed")}
              </FilterChip>
            </span>
          }
          trailing={
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="label me-1">{t("severity.label")}</span>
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
          rowKey={(c) => c.id}
          minWidth="900px"
          emptyAction={
            state.lists.sev.length ? (
              <Link href={href({ sev: null, page: null })}>
                <Button size="sm" variant="subtle">
                  {t("common.clearAll")}
                </Button>
              </Link>
            ) : undefined
          }
        />
      </Card>

      <Note tone="neutral">{t("portal.evidenceNote")}</Note>
      <p className="text-[12px] text-ink-3">
        <span className="num font-medium text-ink-2">{fmtNum(all.length, locale)}</span>{" "}
        {t("common.total").toLowerCase()}
      </p>
    </>
  );
}
