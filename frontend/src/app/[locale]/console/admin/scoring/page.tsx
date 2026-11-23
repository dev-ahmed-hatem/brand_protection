import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, listScoringRules, severityBands } from "@/lib/data";
import { fmtNum, sevHex } from "@/lib/format";
import {
  makeHref,
  paginate,
  readTableState,
  sortRows,
  type RawParams,
} from "@/lib/tableState";
import { DataTable, tableLabels, type Column } from "@/components/ui/DataTable";
import type { ScoringRule } from "@/lib/types";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  FilterChip,
  Input,
  Meter,
  Note,
  SectionHead,
  SeverityChip,
  Toggle,
  cn,
} from "@/components/ui/primitives";

/* Scoring rule editor.
 *
 * The claim: severity is set by a weighted rule engine whose rules and
 * weights are *data*, editable here with change audit and no deployment —
 * and no model output ever sets a severity. Mandatory rules carry a
 * severity floor and cannot be disabled, which is why their toggle is
 * fixed on and their floor is shown explicitly. */

export const instant = false;

export default async function ScoringPage({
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

  /* The endpoints behind this screen each call `require('scoring_rule.manage')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("scoring_rule.manage"))) {
    return <NotPermitted capability="scoring_rule.manage" locale={locale} t={t} />;
  }

  const base = `/${locale}/console/admin/scoring`;

  const [rules, bands] = await Promise.all([listScoringRules(), severityBands()]);
  const maxWeight = Math.max(...rules.map((r) => r.weight));

  const state = readTableState(sp, { defaultSort: "weight" });
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, patch);

  const filteredRules = rules.filter((r) => (sp.on === "1" ? r.enabled : true)).filter(
    (r) => (sp.req === "1" ? r.mandatory : true),
  );
  const sortedRules = sortRows(filteredRules, state, {
    rule: (r) => r.label,
    weight: (r) => r.weight,
    floor: (r) => r.floor ?? "",
    enabled: (r) => (r.enabled ? 1 : 0),
  });
  const {
    rows: ruleRows,
    page: rulePage,
    total: ruleTotal,
  } = paginate(sortedRules, state);

  const ruleColumns: Array<Column<ScoringRule>> = [
    {
      key: "rule",
      label: t("scoring.rule"),
      sortable: true,
      cell: (r) => (
        <div className={cn(!r.enabled && "opacity-55")}>
          <span className="flex flex-wrap items-center gap-2">
            <span className="text-body font-medium text-ink">
              {locale === "ar" ? r.labelAr : r.label}
            </span>
            {r.mandatory ? (
              <span
                className="rounded-xs border border-crit/30 bg-crit-subtle px-1 py-px text-micro font-bold uppercase tracking-wider text-crit-ink"
                title={t("scoring.mandatoryHint")}
              >
                {t("scoring.mandatory")}
              </span>
            ) : null}
          </span>
          <span className="mt-1 flex flex-wrap gap-1">
            {r.appliesTo.map((a) => (
              <span
                key={a}
                className="rounded-xs bg-sunken px-1.5 py-px text-micro text-ink-3"
              >
                {t(`abuse.${a}`)}
              </span>
            ))}
          </span>
        </div>
      ),
    },
    {
      key: "weight",
      label: t("caseDetail.weight"),
      sortable: true,
      width: "206px",
      cell: (r) => (
        <span className="flex items-center gap-2">
          <Input value={String(r.weight)} mono className="w-14 shrink-0 text-center" />
          <Meter
            value={r.weight}
            max={maxWeight}
            tone={r.mandatory ? "crit" : "ink"}
            className="min-w-0 grow"
          />
        </span>
      ),
    },
    {
      key: "floor",
      label: t("scoring.floor"),
      sortable: true,
      width: "136px",
      cell: (r) =>
        r.floor ? (
          <SeverityChip severity={r.floor} label={t(`severity.${r.floor}`)} size="sm" />
        ) : (
          <span className="text-body text-muted">—</span>
        ),
    },
    {
      key: "enabled",
      label: t("scoring.enabled"),
      sortable: true,
      align: "center",
      width: "104px",
      cell: (r) => <Toggle on={r.enabled} label={t("scoring.enabled")} />,
    },
  ];

  return (
    <div className="flex flex-col gap-5">
      <SectionHead
        title={t("scoring.title")}
        caption={t("scoring.subtitle")}
        trailing={
          <Button variant="primary" size="sm">
            {t("common.save")}
          </Button>
        }
      />

      <Note tone="accent">{t("caseDetail.scoreExplain")}</Note>

      {/* Severity bands. The mapping from score to severity is itself
          configuration, so it is shown as a band table rather than implied. */}
      <Card>
        <CardHead title={t("scoring.bands")} dense />
        <CardBody className="px-5 py-4">
          <ul className="flex flex-col gap-2.5">
            {bands.map((b) => (
              <li key={b.severity} className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
                <span className="basis-[112px]">
                  <SeverityChip severity={b.severity} label={t(`severity.${b.severity}`)} size="sm" />
                </span>
                <span className="num shrink-0 basis-[96px] text-body text-ink-2">
                  {fmtNum(b.from, locale)}–{fmtNum(b.to, locale)}
                </span>
                {/* Band extent drawn against the full 0–130 scale so the
                    relative width of each band is legible at a glance. */}
                <span className="relative block h-3 min-w-0 grow overflow-hidden rounded-xs bg-sunken">
                  <span
                    className="absolute inset-y-0 rounded-xs"
                    style={{
                      insetInlineStart: `${(b.from / 130) * 100}%`,
                      inlineSize: `${((b.to - b.from) / 130) * 100}%`,
                      backgroundColor: sevHex[b.severity],
                    }}
                  />
                </span>
              </li>
            ))}
          </ul>
        </CardBody>
      </Card>

      <Card>
        <CardHead
          title={t("scoring.rule")}
          dense
          trailing={
            <div className="flex flex-wrap items-center gap-1.5">
              <FilterChip
                href={href({ on: sp.on === "1" ? null : "1", page: null })}
                active={sp.on === "1"}
              >
                {t("scoring.enabled")}
              </FilterChip>
              <FilterChip
                href={href({ req: sp.req === "1" ? null : "1", page: null })}
                active={sp.req === "1"}
              >
                {t("scoring.mandatory")}
              </FilterChip>
            </div>
          }
        />
        <DataTable
          rows={ruleRows}
          columns={ruleColumns}
          state={state}
          page={rulePage}
          total={ruleTotal}
          href={href}
          labels={tableLabels(t)}
          rowKey={(r) => r.id}
          minWidth="880px"
        />
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Note tone="warn">{t("scoring.mandatoryHint")}</Note>
        <Note tone="neutral">
          {locale === "ar"
            ? "يمكن لمحلّل أو مُعتمِد تجاوز الخطورة يدوياً، ويُسجّل التجاوز الفاعل والقيمة السابقة والجديدة وسبباً إلزامياً."
            : "An analyst or approver may override a severity manually; the override records the actor, the previous and new values, and a mandatory reason."}
        </Note>
      </div>
    </div>
  );
}
