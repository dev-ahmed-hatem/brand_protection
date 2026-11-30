"use server";

/* Agent output, reviewed — and agents run on demand.
 *
 * Three endpoints, and the shape of all three follows from one rule in
 * FR-AI: an agent reasons, and the application acts. Nothing here applies an
 * agent's output to a case. Accepting a triage proposal does not set the
 * severity; it records that an analyst read the proposal and agreed with it.
 * Changing the severity is a separate, separately audited act with its own
 * mandatory reason (`overrideSeverityAction`), and the two are deliberately
 * not fused — a single button that both agreed with a model and rewrote the
 * case would make "the analyst decided" and "the model decided"
 * indistinguishable in the history, which is exactly what FR-AUD-05
 * forbids.
 *
 * Accept and reject are asymmetric on purpose:
 *
 *   · **Accept** is a decision complete in itself, so it is a one-control
 *     form. There is nothing to say.
 *   · **Reject** carries a mandatory note, because the rejection is the
 *     product. It feeds the evaluation set (FR-AI-12), and "rejected" on its
 *     own tells the golden-dataset maintainer nothing about what was wrong
 *     with the output — which is the only thing that makes the rejection
 *     worth recording.
 *
 * Running an agent by hand is the FR-AI-01 / FR-AI-02 on-demand path, and it
 * is allowed to produce nothing. A provider that is unreachable or a tenant
 * past its spend cap still records an invocation — with an `outcome` saying
 * which — and flags the finding as missing enrichment (FR-AI-10). So these
 * two actions succeed even when no output was produced, and the screen reads
 * the outcome off the new row rather than from a message in the redirect.
 * Detection, scoring and reporting are untouched either way, which is the
 * requirement that outcome exists to make visible.
 *
 * `agent_output.review` is held by super_admin, analyst and approver. It is
 * checked on every call below regardless of what the screen drew
 * (FR-RBAC-02): operator_admin does not hold it, so the controls are drawn
 * disabled for that role with the capability named — presentation, not the
 * control.
 */

import { redirect } from "next/navigation";
import { post } from "./api";
import { failure, localeOf, refuse, safeBack } from "./formResult";

/** Where a review may return the viewer to.
 *
 *  The case screen is the only place these controls exist today. The review
 *  queue and the operations screen are allowed because both already list
 *  work awaiting a human decision, and a pending proposal belongs on them —
 *  when it gets there, the control will land back where it was pressed
 *  without this list needing to change. */
function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [
      `/${locale}/console/cases`,
      `/${locale}/console/review`,
      `/${locale}/console/operations`,
    ],
    `/${locale}/console/cases`,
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

/* ── Reviewing a proposal (FR-AI-12) ──────────────────────────────────── */

/**
 * Agree with what an agent proposed.
 *
 * No note: agreement needs no explanation, and a field nobody fills is a
 * field that teaches people to skip fields.
 *
 * A refusal here is worth reading rather than swallowing, and there is no
 * panel to reopen — so it lands in the same place the other one-control
 * decisions on the case screen put theirs. The two that actually occur are a
 * proposal somebody else reviewed while this screen was open, which the
 * service refuses while naming the decision already recorded, and a role
 * without `agent_output.review`. Both arrive in the backend's own wording,
 * in both languages.
 */
export async function acceptProposalAction(form: FormData): Promise<void> {
  await act(form, () =>
    post(`/agents/invocations/${id(form, "invocationId")}/review`, {
      decision: "accepted",
    }),
  );
}

/**
 * Reject what an agent proposed, saying what was wrong with it.
 *
 * The note is required here rather than only marked required in the markup,
 * because the endpoint accepts an empty one. A rejection with no note is a
 * row in the evaluation set that cannot be learned from, and the refusal is
 * local — the server has no opinion about it — so it travels as the same
 * three keys a server refusal does and is read in the same place.
 */
export async function rejectProposalAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const panel = `&act=proposal&id=${id(form, "invocationId")}`;
  const note = text(form, "reason");

  if (!note) {
    redirect(
      refuse(
        back,
        "Say what was wrong with the output. The note is what the evaluation set learns from.",
        "اذكر الخطأ في المخرجات. الملاحظة هي ما تتعلّمه مجموعة التقييم.",
        panel,
      ),
    );
  }

  await act(
    form,
    () =>
      post(`/agents/invocations/${id(form, "invocationId")}/review`, {
        decision: "rejected",
        note,
      }),
    panel,
  );
}

/* ── Running an agent by hand ─────────────────────────────────────────── */

/** The run that was just produced, as `?id=`.
 *
 *  A plain redirect back would land on the case screen's first tab with the
 *  new card two tabs away and nothing to say it arrived. The case screen
 *  already treats `?id=` naming an agent run as "this run is what you came
 *  for" and opens the agents tab on it, so the id the endpoint returns is
 *  the whole answer — no second query key, and no state held on the client.
 *
 *  Unparseable or absent, the plain destination is used: the run happened
 *  either way, and the screen reads it off the case like any other. */
function atRun(to: string, result: unknown): string {
  const run = (result as { run?: { id?: unknown } } | null)?.run;
  const runId = typeof run?.id === "string" ? run.id : "";
  if (!runId) return to;
  return `${to}${to.includes("?") ? "&" : "?"}id=${encodeURIComponent(runId)}`;
}

/**
 * Run an agent over this case now, and come back looking at what it said.
 *
 * Re-runnable deliberately: each run is its own invocation with its own
 * audit record, cost and review decision, and a second one after the
 * evidence was re-captured is a different question asked of the same case.
 * Nothing is overwritten, so the screen shows the history of what was asked
 * rather than only the latest answer.
 *
 * There is no failure path for an agent that could not run. An unreachable
 * provider or an exhausted budget still records an invocation carrying the
 * reason (FR-AI-10), so the card explains itself and the ordinary redirect
 * is the right one — a refusal here would say the press failed when what
 * failed was the model, and would leave the recorded gap unmentioned.
 */
async function run(
  form: FormData,
  call: () => Promise<unknown>,
): Promise<never> {
  const back = returnTo(localeOf(form), form);

  let result: unknown;
  try {
    result = await call();
  } catch (error) {
    redirect(failure(back, error));
  }

  redirect(atRun(back, result));
}

/** FR-AI-01 — propose an abuse type, a severity and a duplicate, each claim
 *  citing the evidence it rests on. */
export async function runTriageAction(form: FormData): Promise<void> {
  await run(form, () => post("/agents/triage", { caseId: text(form, "caseId") }));
}

/** FR-AI-02 — summary, related cases and next steps, every factual claim
 *  citing a specific evidence object. */
export async function runInvestigationAction(form: FormData): Promise<void> {
  await run(form, () =>
    post("/agents/investigate", { caseId: text(form, "caseId") }),
  );
}
