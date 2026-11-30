import Link from "next/link";
import type { Locale, T } from "@/i18n";
import type { ScoreSimulation, ScoringRule, Severity } from "@/lib/types";
import {
  OBSERVATION_GROUPS,
  type ObservationField,
  type RawObservation,
} from "@/lib/observation";
import { fmtNum, lri, sevHex } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  cn,
  FieldLabel,
  Input,
  Meter,
  Note,
  Num,
  Select,
  SeverityChip,
  Tag,
} from "@/components/ui/primitives";
import { Context, Panel, Submit } from "@/components/domain/formShell";
import { IconLock } from "@/components/chrome/icons";
import { setRuleWeightAction } from "@/lib/scoringActions";

/* ─────────────────────────────────────────────────────────────────────────
 * Editing the catalogue that decides severity, and asking what it would do.
 *
 * The screen makes one claim and these two panels are how it is shown rather
 * than asserted: severity comes from a weighted rule engine whose rules are
 * *data*, and no model output ever sets one (FR-SCORE-02/03).
 *
 *   · **The rule panel** changes one weight, with everything needed to
 *     decide it on screen: the predicate's own code, what it applies to, the
 *     floor it forces if it is mandatory, and — the part people get wrong —
 *     that the change applies to what is scored next and not to what has
 *     already been scored.
 *
 *   · **The simulate panel** is a `method="get"` form. No action, no client
 *     state: submitting puts the observation in the query string, the page
 *     reads it back and asks the engine. That is what makes a simulation
 *     survive the weight edit it leads to — every factor links to its rule,
 *     carrying the score at the time, and the edit returns to this same URL
 *     with the result recomputed against the new catalogue.
 *
 * Nothing here authorises anything. `scoring_rule.manage` is re-checked on
 * every call (FR-RBAC-02), and the mandatory switch is refused by the server
 * whatever this draws.
 * ───────────────────────────────────────────────────────────────────────── */

/* ── One rule ──────────────────────────────────────────────────────────── */

export function RulePanel({
  rule,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  rule: ScoringRule;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  const ar = locale === "ar";

  return (
    <Panel
      title={ar ? rule.labelAr : rule.label}
      hint={rule.description || undefined}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
        {/* The predicate's own name. It is what the catalogue health check
            reports against and what a developer would grep for, so it is on
            screen rather than hidden behind the label. */}
        <span className="flex items-center gap-1.5">
          <span className="label">{t("scoring.code")}</span>
          <span className="ident text-body text-ink-2" dir="ltr">
            {rule.code}
          </span>
        </span>
        {rule.floor ? (
          <span className="flex items-center gap-1.5">
            <span className="label">{t("scoring.floor")}</span>
            <SeverityChip severity={rule.floor} label={t(`severity.${rule.floor}`)} size="sm" />
          </span>
        ) : null}
        {rule.updatedBy ? (
          <span className="flex items-center gap-1.5">
            <span className="label">{t("common.updatedBy")}</span>
            <span className="text-body text-ink-2">{rule.updatedBy}</span>
          </span>
        ) : null}
      </div>

      <div className="flex flex-col gap-1.5">
        <span className="label">{t("scoring.appliesTo")}</span>
        <span className="flex flex-wrap gap-1.5">
          {rule.appliesTo.map((a) => (
            <Tag key={a}>{t(`abuse.${a}`)}</Tag>
          ))}
        </span>
      </div>

      {rule.mandatory ? (
        <Note tone="warn">{t("scoring.mandatoryHint")}</Note>
      ) : null}

      <form action={setRuleWeightAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="ruleId" value={rule.id} />

        <label className="flex flex-col gap-1.5">
          <FieldLabel hint={t("scoring.weightHint")}>{t("caseDetail.weight")}</FieldLabel>
          {/* `pattern` so a typo is refused natively, before it reaches a
              form that would have to explain it. The bound itself is the
              server's, and says why it exists. */}
          <Input
            name="weight"
            value={String(rule.weight)}
            mono
            required
            inputMode="numeric"
            pattern="-?\d{1,3}"
            maxLength={4}
            className="max-w-[140px]"
          />
        </label>

        {/* The thing an operator expects to be false and is not. */}
        <Note tone="accent">{t("scoring.appliesNextHint")}</Note>

        <Submit label={t("common.save")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/* ── Simulation ────────────────────────────────────────────────────────── */

/**
 * Describe a candidate and see what the catalogue makes of it.
 *
 * A GET form, which is the whole trick: the browser puts every field in the
 * query string, so the simulation is a link. There is no server action
 * because nothing is written — the engine is being asked a question, not
 * told something.
 *
 * Unticked checkboxes and empty numbers do not submit, so the engine's own
 * default applies for anything not described. "Not observed" and "observed
 * to be false" are the same thing to a scan, and the defaults encode that.
 */
export function SimulateForm({
  observation,
  t,
  base,
}: {
  observation: RawObservation;
  t: T;
  base: string;
}) {
  const value = (field: ObservationField) => observation[field.name] ?? "";

  return (
    <form method="get" action={base} className="flex flex-col gap-4">
      {/* Keeps the panel open across a submit; the rest of the query is
          rebuilt from the fields below. `sim` rather than `act` because a
          returned-to URL keeps this and deliberately drops an `act`. */}
      <input type="hidden" name="sim" value="1" />

      <div className="grid grid-cols-1 gap-x-6 gap-y-5 md:grid-cols-2 xl:grid-cols-3">
        {OBSERVATION_GROUPS.map((group) => (
          <fieldset key={group.label} className="flex min-w-0 flex-col gap-2">
            <legend className="contents">
              <span className="label">{t(`scoring.obsGroups.${group.label}`)}</span>
            </legend>

            {group.fields.map((field) =>
              field.kind === "bool" ? (
                <label key={field.name} className="flex items-baseline gap-2">
                  <input
                    type="checkbox"
                    name={field.name}
                    value="1"
                    defaultChecked={value(field) === "1"}
                    className="accent-accent"
                  />
                  <span className="text-body leading-snug text-ink-2">
                    {t(`scoring.obs.${field.label}`)}
                  </span>
                </label>
              ) : field.kind === "int" ? (
                <label key={field.name} className="flex flex-col gap-1">
                  <span className="text-body text-ink-2">
                    {t(`scoring.obs.${field.label}`)}
                  </span>
                  <Input
                    name={field.name}
                    value={String(value(field))}
                    mono
                    inputMode="numeric"
                    pattern={field.pattern}
                    maxLength={5}
                  />
                </label>
              ) : (
                <label key={field.name} className="flex flex-col gap-1">
                  <span className="text-body text-ink-2">
                    {t(`scoring.obs.${field.label}`)}
                  </span>
                  <Select
                    name={field.name}
                    value={String(value(field))}
                    options={(field.options ?? []).map((option) => ({
                      value: option,
                      label: option
                        ? t(`${field.optionPrefix}.${option}`)
                        : t("common.none"),
                    }))}
                  />
                </label>
              ),
            )}
          </fieldset>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3.5">
        <Button type="submit" variant="primary">
          {t("scoring.simulate")}
        </Button>
        <Link
          href={`${base}?sim=1`}
          className="px-1 text-body font-medium text-ink-3 hover:text-ink hover:underline"
        >
          {t("common.clearAll")}
        </Link>
      </div>
    </form>
  );
}

/**
 * What the engine made of it.
 *
 * Every factor links to the rule that produced it, carrying this score in
 * `was` — so changing a weight and coming back shows the move rather than
 * asking the reader to remember a number. That link is the reason `ruleId`
 * is on the factor payload at all.
 */
export function SimulationResult({
  result,
  was,
  factorHref,
  t,
  locale,
}: {
  result: ScoreSimulation;
  /** The score before the weight edit that led back here, if there was one. */
  was: number | null;
  factorHref: (ruleId: string) => string;
  t: T;
  locale: Locale;
}) {
  const ar = locale === "ar";
  const delta = was === null ? null : result.score - was;
  const contributions = result.factors.map((f) => Math.abs(f.contribution));
  const widest = Math.max(1, ...contributions);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <span className="flex items-baseline gap-2">
          {/* One `<Num>` around the whole fraction: a neutral slash between
              two separate runs resolves to the paragraph direction and
              renders 72/100 as 100/72 in Arabic. */}
          <Num className="text-hero font-semibold text-ink">
            {fmtNum(result.score, locale)}/{fmtNum(result.scoreMax, locale)}
          </Num>
          <SeverityChip
            severity={result.severity}
            label={t(`severity.${result.severity}`)}
          />
        </span>

        {was === null || delta === null ? null : (
          <span className="flex items-center gap-1.5">
            <span className="label">{t("scoring.wasScore")}</span>
            {/* Both numbers and the arrow between them in one `<Num>`: as
                separate runs the arrow is a neutral character and resolves
                to the paragraph direction, so Arabic would read the move
                backwards. */}
            <Num
              className={cn(
                "text-ui font-semibold",
                delta > 0 ? "text-crit-ink" : delta < 0 ? "text-ok-ink" : "text-ink-3",
              )}
            >
              {fmtNum(was, locale)} → {fmtNum(result.score, locale)}
            </Num>
          </span>
        )}
      </div>

      {/* FR-SCORE-04/05 — when a mandatory floor beat the arithmetic, the
          screen says which rule did it. "High" on its own is not an
          explanation; "high because a credential form was found" is. */}
      {result.floorSeverity && result.floorFrom ? (
        <Note tone="warn">
          {t("scoring.floorApplied", {
            severity: t(`severity.${result.floorSeverity}`),
            rule: result.floorFrom,
          })}
        </Note>
      ) : null}

      {result.factors.length ? (
        <ul className="flex flex-col">
          {result.factors.map((f) => (
            <li
              key={f.code}
              className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border-subtle py-2 last:border-0"
            >
              <span className="flex min-w-0 flex-[2] items-center gap-2">
                {f.mandatory ? (
                  <span
                    className="flex shrink-0 items-center"
                    title={lri(t("scoring.mandatoryHint"))}
                  >
                    <IconLock className="size-3.5 text-crit-ink" />
                    <span className="sr-only">{t("scoring.mandatory")}</span>
                  </span>
                ) : null}
                {f.ruleId ? (
                  <Link
                    href={factorHref(f.ruleId)}
                    className="min-w-0 truncate text-body font-medium text-ink hover:text-accent-text hover:underline"
                  >
                    {ar ? f.labelAr : f.label}
                  </Link>
                ) : (
                  <span className="min-w-0 truncate text-body font-medium text-ink">
                    {ar ? f.labelAr : f.label}
                  </span>
                )}
              </span>

              <span className="flex min-w-0 flex-1 items-center gap-2">
                <Meter
                  value={Math.abs(f.contribution)}
                  max={widest}
                  tone={f.mandatory ? "crit" : "ink"}
                  className="min-w-0 grow"
                  label={lri(ar ? f.labelAr : f.label)}
                />
                {/* No width or text-align on the `.num` span itself —
                    `.num` sets its own direction, so `text-end` resolves
                    against that rather than the page and pins the value to
                    the wrong side in Arabic. The wrapper does the layout. */}
                <span className="flex w-10 shrink-0 justify-end">
                <Num
                  className={cn(
                    "text-body font-semibold",
                    f.contribution < 0 ? "text-ok-ink" : "text-ink",
                  )}
                >
                  {f.contribution > 0 ? "+" : ""}
                  {fmtNum(f.contribution, locale)}
                </Num>
                </span>
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <Note tone="neutral">{t("scoring.noFactors")}</Note>
      )}

      {/* A key the engine did not recognise is named rather than dropped:
          a simulation run against a field this version has never heard of
          is an answer to a different question. */}
      {result.ignoredKeys.length ? (
        <Note tone="warn">
          {t("scoring.ignoredKeys")} {result.ignoredKeys.join(", ")}
        </Note>
      ) : null}
    </div>
  );
}

/** The band a score falls in, drawn as the full 0–100 scale with the score
 *  marked. Shown under a simulation because "72" means nothing without the
 *  thresholds it is being measured against. */
export function ScoreScale({
  score,
  bands,
  t,
  locale,
}: {
  score: number;
  bands: Array<{ severity: Severity; from: number; to: number }>;
  t: T;
  locale: Locale;
}) {
  const max = Math.max(...bands.map((b) => b.to));

  return (
    <div className="flex flex-col gap-1.5">
      <span className="label">{t("scoring.bands")}</span>
      <span className="relative block h-4 w-full overflow-hidden rounded-xs bg-sunken">
        {bands.map((b) => (
          <span
            key={b.severity}
            className="absolute inset-y-0"
            style={{
              insetInlineStart: `${(b.from / max) * 100}%`,
              inlineSize: `${((b.to - b.from) / max) * 100}%`,
              backgroundColor: sevHex[b.severity],
            }}
          />
        ))}
        {/* The marker is a notch rather than a colour change, because the
            band underneath is already carrying colour and severity must
            never be read from colour alone. */}
        <span
          className="absolute inset-y-0 w-0.5 bg-ink shadow-xs"
          style={{ insetInlineStart: `calc(${(score / max) * 100}% - 1px)` }}
          aria-hidden
        />
      </span>
      <span className="flex justify-between text-micro text-ink-3">
        <Num>{fmtNum(0, locale)}</Num>
        <Num>{fmtNum(max, locale)}</Num>
      </span>
    </div>
  );
}

/** The simulate panel: the form, and the answer when there is one. */
export function SimulatePanel({
  observation,
  result,
  was,
  bands,
  factorHref,
  base,
  closeHref,
  t,
  locale,
  error,
}: {
  observation: RawObservation;
  result: ScoreSimulation | null;
  was: number | null;
  bands: Array<{ severity: Severity; from: number; to: number }>;
  factorHref: (ruleId: string) => string;
  base: string;
  closeHref: string;
  t: T;
  locale: Locale;
  error?: string;
}) {
  return (
    <Card className="border-accent-border">
      <CardHead
        title={t("scoring.simulate")}
        caption={t("scoring.simulateHint")}
        dense
        trailing={
          <Link
            href={closeHref}
            className="text-body font-medium text-ink-3 hover:text-ink hover:underline"
          >
            {t("actions.close")}
          </Link>
        }
      />
      <CardBody className="flex flex-col gap-5 px-5 py-4">
        {error ? <Note tone="bad">{error}</Note> : null}

        {result ? (
          <div className="flex flex-col gap-4 rounded-sm border border-border bg-sunken/50 px-4 py-3.5">
            <SimulationResult
              result={result}
              was={was}
              factorHref={factorHref}
              t={t}
              locale={locale}
            />
            <ScoreScale score={result.score} bands={bands} t={t} locale={locale} />
          </div>
        ) : null}

        <SimulateForm observation={observation} t={t} base={base} />

        <Note tone="neutral">{t("scoring.simulateScopeHint")}</Note>
      </CardBody>
    </Card>
  );
}
