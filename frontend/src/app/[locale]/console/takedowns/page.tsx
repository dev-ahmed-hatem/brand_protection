import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { listTakedowns, listTenants, takedownPipeline } from "@/lib/data";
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
  LinkButton,
  Card,
  CardBody,
  CardHead,
  FilterChip,
  Identifier,
  Meter,
  Note,
  Num,
  SectionHead,
  SeverityChip,
  StatTile,
  TenantMark,
} from "@/components/ui/primitives";
import { PipelineBar } from "@/components/domain/charts";
import { ActionButton } from "@/components/domain/formShell";
import { approveTakedownAction } from "@/lib/caseActions";
import type { Case, Severity, TakedownDraft } from "@/lib/types";

/* Takedown pipeline.
 *
 * The pipeline bar answers "where is the work stuck?" — which in practice is
 * either our approval queue or the provider's inbox, and the two have very
 * different remedies. */

export const instant = false;

/* State colours split into fill and ink, for the same reason the severity
 * ramp is: a value chosen to read as a 3:1 chart segment does not hold
 * 4.5:1 as label text. `under_review` proves it — the amber fill is 1.95:1
 * and would be unreadable as a word. */
const STATE_FILL: Record<string, string> = {
  drafted: "var(--color-stage-draft)",
  pending_approval: "var(--color-accent)",
  submitted: "var(--color-stage-sent)",
  under_review: "var(--color-med)",
  removed: "var(--color-ok)",
  rejected: "var(--color-crit)",
};

const STATE_INK: Record<string, string> = {
  drafted: "var(--color-info-ink)",
  pending_approval: "var(--color-accent-text)",
  submitted: "var(--color-accent-text)",
  under_review: "var(--color-med-ink)",
  removed: "var(--color-ok-ink)",
  rejected: "var(--color-crit-ink)",
};

const SEV_RANK: Record<Severity, number> = {
  critical: 5,
  high: 4,
  medium: 3,
  low: 2,
  informational: 1,
};

const PIPELINE_STATES = [
  "drafted",
  "pending_approval",
  "submitted",
  "under_review",
  "removed",
  "rejected",
] as const;

/** Takedown states and case states overlap but are not identical. */
function stateLabelKey(s: TakedownDraft["state"]): string {
  switch (s) {
    case "drafted":
      return "state.takedown_drafted";
    case "removed":
      return "state.resolved_removed";
    case "rejected":
      return "state.resolved_rejected";
    case "approved":
    case "acknowledged":
      return "state.submitted";
    default:
      return `state.${s}`;
  }
}

type Row = { case: Case; takedown: TakedownDraft };

export default async function TakedownsPage({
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
  const base = `/${locale}/console/takedowns`;

  const state = readTableState(sp, { defaultSort: "severity", listKeys: ["st", "tenant"] });
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, patch);

  const all = await listTakedowns();
  const pipeline = await takedownPipeline();
  const tenants = await listTenants();

  const submitted = all.filter((r) =>
    ["submitted", "acknowledged", "under_review"].includes(r.takedown.state),
  );
  const removed = all.filter((r) => r.takedown.state === "removed");
  const pending = all.filter((r) => r.takedown.state === "pending_approval");

  const filtered = all
    .filter((r) => !state.lists.st.length || state.lists.st.includes(r.takedown.state))
    .filter((r) => !state.lists.tenant.length || state.lists.tenant.includes(r.case.tenantId));

  const sorted = sortRows(filtered, state, {
    severity: (r) => SEV_RANK[r.case.severity],
    identifier: (r) => r.case.identifier,
    provider: (r) => r.takedown.provider,
    tdstate: (r) => r.takedown.state,
    drafted: (r) => r.takedown.draftedBy,
    days: (r) => r.takedown.daysOpen ?? 0,
  });

  const { rows, page, total } = paginate(sorted, state);
  const activeFilters = state.lists.st.length + state.lists.tenant.length;

  const columns: Array<Column<Row>> = [
    {
      key: "severity",
      label: t("severity.label"),
      sortable: true,
      width: "110px",
      cell: ({ case: c }) => (
        <SeverityChip severity={c.severity} label={t(`severity.${c.severity}`)} size="sm" />
      ),
    },
    {
      key: "identifier",
      label: t("cases.identifier"),
      sortable: true,
      cell: ({ case: c, takedown: td }) => {
        const tenant = tenants.find((x) => x.id === c.tenantId)!;
        return (
          <Link href={`/${locale}/console/cases/${c.id}`} className="flex flex-col gap-0.5">
            <span className="group-hover:underline">
              <Identifier value={c.identifier} confusable={c.confusable} />
            </span>
            <span className="flex items-center gap-1.5 text-meta text-ink-3">
              <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
              {tenant.shortName}
              {td.sandbox ? (
                <span className="rounded-xs border border-med-ring/35 bg-med-subtle px-1 py-px text-micro font-bold uppercase tracking-wider text-med-ink">
                  {t("takedowns.sandbox")}
                </span>
              ) : null}
            </span>
          </Link>
        );
      },
    },
    {
      key: "provider",
      label: t("caseDetail.provider"),
      sortable: true,
      width: "196px",
      hideBelow: "md",
      cell: ({ takedown: td }) => (
        <>
          <span className="block truncate text-body text-ink">{td.provider}</span>
          <span className="ident block truncate text-micro text-ink-3">{td.playbook}</span>
        </>
      ),
    },
    {
      key: "tdstate",
      label: t("state.label"),
      sortable: true,
      width: "150px",
      cell: ({ takedown: td }) => (
        <span
          className="inline-flex items-center gap-1.5 text-body font-medium"
          style={{ color: STATE_INK[td.state] }}
        >
          <span
            aria-hidden
            className="marked inline-block size-2 shrink-0 rounded-full"
            style={{
              backgroundColor: STATE_FILL[td.state] ?? "var(--color-stage-draft)",
              ["--ring" as string]: STATE_INK[td.state] ?? "rgb(15 23 42 / 0.2)",
            }}
          />
          {t(stateLabelKey(td.state))}
        </span>
      ),
    },
    {
      key: "drafted",
      label: t("caseDetail.actor"),
      sortable: true,
      width: "130px",
      hideBelow: "lg",
      cell: ({ takedown: td }) => (
        <>
          <span className="block truncate text-body text-ink-2">{td.draftedBy}</span>
          {td.approvedBy ? (
            <span className="block truncate text-micro text-ok-ink">✓ {td.approvedBy}</span>
          ) : null}
        </>
      ),
    },
    {
      key: "days",
      label: t("takedowns.daysOpen"),
      sortable: true,
      align: "end",
      width: "84px",
      cell: ({ takedown: td }) => (
        <Num className="text-body text-ink-2">
          {td.daysOpen != null ? fmtNum(td.daysOpen, locale) : age(td.draftedAt)}
        </Num>
      ),
    },
    {
      key: "action",
      label: "",
      srLabel: t("common.actions"),
      align: "end",
      width: "110px",
      cell: ({ case: c, takedown: td }) =>
        td.state === "pending_approval" ? (
          /* Back to this view, filters and sort intact: approving one of
             forty rows should not cost you your place in the list. */
          <ActionButton
            action={approveTakedownAction}
            fields={{ takedownId: td.id }}
            locale={locale}
            back={href({})}
            label={t("review.approve")}
            variant="primary"
            disabled={!td.canApprove}
            title={td.canApprove ? undefined : t("review.cannotApproveOwn")}
          />
        ) : (
          <Link
            href={`/${locale}/console/cases/${c.id}`}
            className="t-fast text-body font-medium text-accent-text hover:underline"
          >
            {t("common.viewCase")}
          </Link>
        ),
    },
  ];

  return (
    <>
      <SectionHead title={t("takedowns.title")} caption={t("takedowns.subtitle")} />

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1fr_minmax(0,340px)]">
        <Card>
          <CardHead title={t("takedowns.pipeline")} dense />
          <CardBody className="px-5 py-4">
            <PipelineBar
              locale={locale}
              stages={pipeline.map((s) => ({
                label: t(stateLabelKey(s.state as TakedownDraft["state"])),
                count: s.count,
                color: STATE_FILL[s.state] ?? "var(--color-stage-draft)",
              }))}
            />
          </CardBody>
        </Card>

        <Card>
          <CardHead title={t("takedowns.quotaUsed")} dense />
          <CardBody className="flex flex-col gap-4 px-5 py-4">
            {tenants
              .filter((x) => x.takedownsAllowed != null)
              .map((x) => {
                const pct = x.takedownsUsed / (x.takedownsAllowed ?? 1);
                return (
                  <div key={x.id} className="flex flex-col gap-1.5">
                    <div className="flex items-center gap-2">
                      <TenantMark mark={x.mark} accent={x.accent} size="sm" />
                      <span className="min-w-0 flex-1 truncate text-body font-medium text-ink">
                        {locale === "ar" ? x.nameAr : x.name}
                      </span>
                      <Num className="shrink-0 text-body text-ink-2">
                        {fmtNum(x.takedownsUsed, locale)} / {fmtNum(x.takedownsAllowed!, locale)}
                      </Num>
                    </div>
                    <Meter
                      value={x.takedownsUsed}
                      max={x.takedownsAllowed!}
                      tone={pct > 0.85 ? "crit" : pct > 0.6 ? "med" : "accent"}
                    />
                  </div>
                );
              })}
            <Note>{t("takedowns.quotaNote")}</Note>
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-6 gap-y-6 px-5 py-5 sm:grid-cols-3 sm:gap-x-8">
          <StatTile
            caption={t("review.groups.approvals")}
            value={fmtNum(pending.length, locale)}
            tone={pending.length ? "accent" : "ink"}
          />
          <StatTile
            caption={t("takedowns.awaitingProvider")}
            value={fmtNum(submitted.length, locale)}
            hint={t("takedowns.reVerifyNote")}
          />
          <StatTile
            caption={t("state.resolved_removed")}
            value={fmtNum(removed.length, locale)}
            tone="ok"
          />
        </CardBody>
      </Card>

      <Card>
        <CardHead
          title={t("takedowns.title")}
          dense
          trailing={
            <div className="flex flex-wrap items-center gap-1.5">
              {PIPELINE_STATES.map((s) => (
                <FilterChip
                  key={s}
                  href={href({ st: toggleInList(state.lists.st, s), page: null })}
                  active={state.lists.st.includes(s)}
                >
                  {t(stateLabelKey(s))}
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
          rowKey={(r) => r.takedown.id}
          minWidth="1020px"
          emptyAction={
            activeFilters ? (
              <LinkButton href={base} size="sm" variant="subtle">
                  {t("common.clearAll")}
                </LinkButton>
            ) : undefined
          }
        />
      </Card>

      <Note tone="accent">{t("takedowns.sandboxNote")}</Note>
    </>
  );
}
