"use server";

/* The rule catalogue that decides severity.
 *
 * Two writes, both `PATCH /scoring/rules/{id}`: a weight, and whether a rule
 * is in play at all. The claim this screen exists to make is that severity
 * is set by a weighted rule engine whose rules are *data* — editable with an
 * audit record and no deployment — and that no model output ever sets one
 * (FR-SCORE-02/03).
 *
 * Three things follow from that and shape what is here:
 *
 *   · **A weight change changes what is scored next, not what was scored.**
 *     Findings already scored keep their score and the factors that explain
 *     it; `GET /scoring/explain/{case}` reads stored factors rather than
 *     recomputing, so a case stays explicable in the terms it was actually
 *     judged by. An operator reasonably expects the opposite, so the panel
 *     says it next to the field rather than leaving it to be discovered.
 *
 *   · **A mandatory rule cannot be disabled.** It implements a severity
 *     floor the specification requires (FR-SCORE-04/05). The switch is drawn
 *     fixed-on with the reason stated, and the endpoint refuses the post
 *     regardless of what was drawn.
 *
 *   · **A weight is bounded, and the bound is not pedantry.** The score is
 *     clamped to 0-100, so an absurd weight does not fail — it quietly pins
 *     every matching case to the maximum, and the mistake surfaces weeks
 *     later as "why is everything critical". The server refuses it in those
 *     words; this layer does not re-check.
 *
 * Simulation is not here. `POST /scoring/simulate` writes nothing — it asks
 * the engine what it makes of a hypothetical — so it is a read in
 * `lib/data.ts`, and the observation being simulated lives in the URL.
 */

import { redirect } from "next/navigation";
import { patch } from "./api";
import { failure, localeOf, safeBack } from "./formResult";

/** Where a scoring action may return the viewer to.
 *
 *  One screen, but the query carries the table's filters and sort and — when
 *  the edit was reached from a simulation — the whole observation being
 *  simulated, so the result is re-rendered against the new weight. */
function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [`/${locale}/console/admin/scoring`],
    `/${locale}/console/admin/scoring`,
  );
}

async function act(
  form: FormData,
  call: () => Promise<unknown>,
  panel = "",
): Promise<never> {
  const back = returnTo(localeOf(form), form);
  try {
    await call();
  } catch (error) {
    redirect(failure(back, error, panel));
  }
  redirect(back);
}

const text = (form: FormData, field: string) => String(form.get(field) ?? "").trim();
const id = (form: FormData, field: string) => encodeURIComponent(text(form, field));

/**
 * Put a rule in or out of play (FR-SCORE-03).
 *
 * Posts the state it wants rather than "flip this", so a double press is
 * idempotent and two tabs cannot race each other into opposite answers —
 * the same shape as the asset monitoring switch.
 *
 * Disabling a mandatory rule is refused by the server, in its own words
 * naming the rule and the floor it implements. That refusal is worth seeing
 * rather than pre-empting here: it is the clearest statement on the screen
 * that FR-SCORE-04/05 are not advisory.
 */
export async function setRuleEnabledAction(form: FormData): Promise<void> {
  const ruleId = id(form, "ruleId");
  await act(
    form,
    () => patch(`/scoring/rules/${ruleId}`, { enabled: form.get("enabled") === "1" }),
    `&act=rule&id=${ruleId}`,
  );
}

/**
 * Change what a factor contributes.
 *
 * Only the weight travels. `enabled` is the switch above and has its own
 * press: sending both from this form would record a change to a rule's
 * availability every time somebody adjusted its weight, and the audit
 * question this catalogue answers — who changed what, and to what — is
 * exactly the one a combined write makes unanswerable.
 *
 * The field is posted as the string it was typed as, not through `Number()`.
 * `Number("")` is 0 and `Number("x")` is NaN, and NaN serialises to `null`
 * — which this endpoint reads as "leave the weight alone". A typo would have
 * looked like a save that did nothing. As a string it reaches the schema,
 * which coerces a number and refuses anything else by name; the bound is
 * then the service's refusal, in its own words.
 */
export async function setRuleWeightAction(form: FormData): Promise<void> {
  const ruleId = id(form, "ruleId");
  await act(
    form,
    () => patch(`/scoring/rules/${ruleId}`, { weight: text(form, "weight") }),
    `&act=rule&id=${ruleId}`,
  );
}
