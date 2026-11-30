import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, listScoringRules, severityBands, simulateScore } from "@/lib/data";
import { errorMessage } from "@/lib/formResult";
import {
  observationKeys,
  readObservation,
  readRawObservation,
} from "@/lib/observation";
import { fmtNum, lri, sevHex } from "@/lib/format";
import {
  makeHref,
  paginate,
  readTableState,
  sortRows,
  type RawParams,
} from "@/lib/tableState";
import { DataTable, tableLabels, type Column } from "@/components/ui/DataTable";
import type { ScoreSimulation, ScoringRule } from "@/lib/types";
import { ActionLink } from "@/components/domain/formShell";
import { RulePanel, SimulatePanel } from "@/components/domain/scoringForms";
import { setRuleEnabledAction } from "@/lib/scoringActions";
import {
  Card,
  CardBody,
  CardHead,
  FilterChip,
  Meter,
  Note,
  Num,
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
 * severity floor and cannot be disabled, which is why their switch is fixed
 * on and their floor is shown explicitly.
 *
 * Two things on this screen are worth knowing before changing them.
 *
 * **There is no global Save.** There never could have been: a single button
 * cannot collect twenty-four rows of inputs without client state, and the
 * endpoint is per-rule anyway. Each decision is its own press — the switch
 * posts the state it wants, and the weight is a panel. One rule, one audit
 * record, one thing to explain later.
 *
 * **A simulation is a URL.** `?sim=1` plus the observation as query
 * parameters, submitted by a plain `method="get"` form. That is what makes
 * the before-and-after work: every factor in the result links to the rule
 * that produced it carrying `was=<score>`, the weight edit returns to the
 * same simulation, and it re-runs against the new catalogue with the move
 * shown. No client state, linkable, and it survives a reload.
 *
 * It is `sim` rather than `act=simulate` for a reason worth keeping. `act`
 * belongs to the write-path convention and `safeBack` strips it from a
 * returned-to URL, precisely so a stale panel is not carried forward — which
 * is right when the panel is the decision being made, and wrong here, where
 * the simulation is the view the decision was made *from* and has to
 * survive it. A question is not an action.
 */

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
  const maxWeight = Math.max(...rules.map((r) => Math.abs(r.weight)));

  const state = readTableState(sp, { defaultSort: "weight" });
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, patch);

  const query = {
    act: typeof sp.act === "string" ? sp.act : undefined,
    sim: typeof sp.sim === "string" ? sp.sim : undefined,
    id: typeof sp.id === "string" ? sp.id : undefined,
    was: typeof sp.was === "string" ? sp.was : undefined,
    error: typeof sp.error === "string" ? sp.error : undefined,
    m: typeof sp.m === "string" ? sp.m : undefined,
    mAr: typeof sp.mAr === "string" ? sp.mAr : undefined,
  };
  const error = errorMessage(locale, query, t("actions.failed"));

  /* Where a form returns to: this view with the panel and any refusal
     stripped, but with the table's filters *and the observation* intact —
     so a weight changed from a simulation lands back on that simulation. */
  const view = href({ act: null, id: null, was: null, error: null, m: null, mAr: null });

  /* ── The simulation, if one is being asked for ──────────────────────── */

  const simulating = query.sim === "1";
  const rawObservation = readRawObservation(sp);

  /* An empty observation is a legitimate question — it is the baseline, a
     registered domain doing nothing — so the panel runs it as soon as it is
     opened rather than waiting for a field to be filled. */
  let simulation: ScoreSimulation | null = null;
  let simulationError: string | undefined;
  if (simulating) {
    try {
      simulation = await simulateScore(readObservation(sp));
    } catch {
      /* The engine refusing a value is the only failure here, and it is
         worth showing in place rather than losing the panel over. */
      simulationError = t("scoring.simulateFailed");
    }
  }

  /* Opening a rule carries the score the simulation is showing, so coming
     back shows the move rather than asking the reader to remember a number.
     The observation rides along in the query by itself. Used by the factor
     list and by the row's own Edit, so both behave the same way. */
  const openRuleHref = (ruleId: string) =>
    href({ act: "rule", id: ruleId, was: simulation ? simulation.score : null });

  /* Where a rule edit returns to. `safeBack` strips `act` and `id` on the
     way out, so the simulation's own `sim`, `was` and observation survive
     and the result recomputes against the new weight. With no simulation
     open there is nothing to survive and this is the plain table. */
  const ruleReturn = href({ id: null, error: null, m: null, mAr: null });

  const openRule =
    query.act === "rule" && query.id ? rules.find((r) => r.id === query.id) : undefined;

  /* ── The catalogue ──────────────────────────────────────────────────── */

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
            {/* The label opens the rule, because the weight is the only
                thing about it that is editable and that is what the panel
                is for. */}
            <Link
              href={openRuleHref(r.id)}
              className="text-body font-medium text-ink hover:text-accent-text hover:underline"
            >
              {locale === "ar" ? r.labelAr : r.label}
            </Link>
            {r.mandatory ? (
              <span
                className="rounded-xs border border-crit/30 bg-crit-subtle px-1 py-px text-micro font-bold uppercase tracking-wider text-crit-ink"
                title={lri(t("scoring.mandatoryHint"))}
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
          {/* A read-out, not an input. A grid of twenty-four live number
              fields with one Save button is a form that cannot work without
              client state — and a weight is a configuration change with an
              audit record, so it is made one at a time in the panel. */}
          <span className="flex w-10 shrink-0 justify-end">
            <Num className="text-body font-semibold text-ink">
              {r.weight > 0 ? "+" : ""}
              {fmtNum(r.weight, locale)}
            </Num>
          </span>
          <Meter
            value={Math.abs(r.weight)}
            max={maxWeight}
            tone={r.mandatory ? "crit" : "ink"}
            className="min-w-0 grow"
            label={lri(locale === "ar" ? r.labelAr : r.label)}
          />
          <ActionLink href={openRuleHref(r.id)}>
            {t("common.edit")}
          </ActionLink>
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
      cell: (r) =>
        /* A mandatory rule's switch is drawn on and inert: it implements a
           floor the specification requires, so there is no state for it to
           be in. The endpoint refuses the post regardless (FR-SCORE-04/05),
           and the reason is in the row's own badge. */
        r.mandatory ? (
          <Toggle
            on
            disabled
            label={t("scoring.enabled")}
            title={lri(t("scoring.mandatoryHint"))}
          />
        ) : (
          <form action={setRuleEnabledAction} className="contents">
            <input type="hidden" name="locale" value={locale} />
            <input type="hidden" name="return" value={view} />
            <input type="hidden" name="ruleId" value={r.id} />
            <input type="hidden" name="enabled" value={r.enabled ? "0" : "1"} />
            <Toggle submit on={r.enabled} label={t("scoring.enabled")} />
          </form>
        ),
    },
  ];

  const disabledCount = rules.filter((r) => !r.enabled).length;

  return (
    <div className="flex flex-col gap-5">
      <SectionHead
        title={t("scoring.title")}
        caption={t("scoring.subtitle")}
        trailing={
          simulating ? null : (
            <ActionLink href={href({ sim: 1 })} variant="primary">
              {t("scoring.simulate")}
            </ActionLink>
          )
        }
      />

      {openRule ? (
        <RulePanel
          rule={openRule}
          t={t}
          locale={locale}
          back={ruleReturn}
          closeHref={ruleReturn}
          error={error}
        />
      ) : null}

      {simulating ? (
        <SimulatePanel
          observation={rawObservation}
          result={simulation}
          was={query.was ? Number(query.was) : null}
          bands={bands}
          factorHref={openRuleHref}
          base={base}
          closeHref={href({
            act: null,
            sim: null,
            id: null,
            was: null,
            error: null,
            m: null,
            mAr: null,
            /* The observation goes with the panel. Leaving it in the URL of
               a closed panel would reopen the same simulation the next time
               one was asked for. */
            ...Object.fromEntries(observationKeys().map((k) => [k, null])),
          })}
          t={t}
          locale={locale}
          error={simulationError}
        />
      ) : null}

      {error && !openRule ? <Note tone="bad">{error}</Note> : null}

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
          caption={
            disabledCount
              ? `${t("scoring.disabledCount")} ${fmtNum(disabledCount, locale)}`
              : undefined
          }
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
          minWidth="920px"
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
