"use server";

/* The case and takedown lifecycle, as server actions.
 *
 * This is the write half of the console's main workflow: triage a case, draft
 * and approve a takedown, submit it, escalate it, decide an escalation, close
 * the case. Every one is a plain `<form action={…}>` — no client state, no
 * fetch in a click handler, and so each still works with scripting off, which
 * is the same shape the sign-in path and the security screens already use.
 *
 * None of these decides anything.
 *
 * That is worth being exact about, because this file posts to the endpoints
 * where separation of duties lives. Whether this user may approve is settled
 * by the takedown service's four-eyes check (FR-RBAC-01, AC-M3-02); whether a
 * case may move from one state to another is settled by the state machine in
 * `apps/cases/services.py` (FR-CASE-02); whether a role may close a case as a
 * false positive is settled by the capability matrix. The screens read
 * `canApprove`, `stateOptions` and `capabilities` purely to decide what to
 * draw, and every endpoint re-checks on the call — a Server Action is a POST
 * route reachable by anyone who can send the same POST, so the control was
 * never the control (FR-RBAC-02).
 *
 * Failures come back as a redirect carrying `?error=`, with `&act=` to keep
 * the panel that produced it open, so the message lands beside the control
 * rather than in client state. The backend's own wording travels in both
 * languages — "a case cannot move from new to resolved_removed, permitted
 * from here: …" is more use than anything this layer could invent.
 *
 * No `refresh()` anywhere below: each action ends in a `redirect`, and a
 * redirect from an action streams the destination's RSC payload freshly
 * rendered. The reads behind these screens are `cache: "no-store"` besides,
 * so there is nothing stale to invalidate.
 */

import { redirect } from "next/navigation";
import { patch, post } from "./api";
import { failure, localeOf, safeBack } from "./formResult";

/** Console sections a lifecycle action may return the viewer to.
 *
 *  Prefixes, because most of these destinations carry an id. The case screen
 *  is the usual one, but the same Approve button exists on the review queue
 *  and the takedown pipeline, and each should land back where it was pressed. */
function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [
      `/${locale}/console/cases`,
      `/${locale}/console/review`,
      `/${locale}/console/takedowns`,
      `/${locale}/console/findings`,
      `/${locale}/console/operations`,
    ],
    `/${locale}/console/cases`,
  );
}

/**
 * Call the API, then go back to the screen the form was submitted from.
 *
 * `panel` is appended to the failure URL only — `&act=reject&id=…` — so a
 * refused action reopens the panel it came from with the reason stated, while
 * a successful one closes it. Never returns: both paths redirect.
 */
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

const id = (form: FormData, field: string) =>
  encodeURIComponent(String(form.get(field) ?? ""));

const text = (form: FormData, field: string) => String(form.get(field) ?? "").trim();

/* ── The case ──────────────────────────────────────────────────────────── */

/**
 * Move a case to another state (FR-CASE-02).
 *
 * The screen offers only the states the server said were legal from here, so
 * this normally succeeds; it is the refusals that are interesting. A case
 * someone else advanced while this screen was open produces a precise
 * `illegal_transition` naming what is permitted instead, and a close with no
 * reason produces a `validation_failed` naming the field — both of which are
 * better read in the panel than guessed at.
 */
export async function transitionCaseAction(form: FormData): Promise<void> {
  await act(
    form,
    () =>
      post(`/cases/${id(form, "caseId")}/transition`, {
        state: text(form, "state"),
        reason: text(form, "reason"),
      }),
    "&act=state",
  );
}

/**
 * Override the computed severity, with a mandatory reason (FR-SCORE-06).
 *
 * The reason is mandatory because the score is explainable by design: an
 * override with no recorded justification replaces a rule engine's reasoning
 * with an unexplained number, and the client report would have to show it
 * that way.
 */
export async function overrideSeverityAction(form: FormData): Promise<void> {
  await act(
    form,
    () =>
      post(`/cases/${id(form, "caseId")}/severity`, {
        severity: text(form, "severity"),
        reason: text(form, "reason"),
      }),
    "&act=severity",
  );
}

/**
 * Assign the case, or clear the assignment (FR-CASE-09).
 *
 * An empty `assigneeId` unassigns, which is how the "Unassign" button works —
 * the endpoint reads a null assignee as deliberate rather than missing.
 */
export async function assignCaseAction(form: FormData): Promise<void> {
  const assigneeId = text(form, "assigneeId");
  await act(form, () =>
    post(`/cases/${id(form, "caseId")}/assign`, {
      assigneeId: assigneeId || null,
    }),
  );
}

/**
 * Close as a false positive and suppress re-detection (FR-AST-04).
 *
 * The suppression window travels with the decision rather than being left to
 * a later screen: a false positive that is not suppressed comes back on the
 * next scan and has to be closed again, which is how a queue fills with the
 * same non-finding.
 */
export async function markFalsePositiveAction(form: FormData): Promise<void> {
  const days = Number(text(form, "suppressDays"));
  await act(
    form,
    () =>
      post(`/cases/${id(form, "caseId")}/false-positive`, {
        reason: text(form, "reason"),
        /* The endpoint's own default is 180 days. Sending NaN because a field
           was left empty would be a 422 about a number nobody typed. */
        suppressDays: Number.isFinite(days) && days > 0 ? Math.trunc(days) : 180,
      }),
    "&act=fp",
  );
}

/**
 * Comment on a case.
 *
 * Visibility is explicit, never inferred: an internal note and a note the
 * client will read in the portal are different acts, and the difference is
 * not recoverable once it has been published to the wrong audience
 * (FR-POR-07). The server treats a tenant user's comment as client-visible
 * regardless of what is sent, because a client cannot write an internal note.
 */
export async function addCaseCommentAction(form: FormData): Promise<void> {
  await act(
    form,
    () =>
      post(`/cases/${id(form, "caseId")}/comments`, {
        body: text(form, "body"),
        visibility:
          text(form, "visibility") === "client_visible"
            ? "client_visible"
            : "internal",
      }),
    "&act=comment",
  );
}

/** Record that removal has been verified (FR-POR-08). */
export async function confirmRemediationAction(form: FormData): Promise<void> {
  await act(form, () =>
    post(`/cases/${id(form, "caseId")}/confirm-remediation`),
  );
}

/* ── The takedown ──────────────────────────────────────────────────────── */

/**
 * Draft a takedown request for a case (FR-TKD, FR-AI-04).
 *
 * `useAgent` asks the drafting agent for provider-appropriate prose; with it
 * off the playbook template is rendered as it stands. Either way the result
 * is a draft that an approver must accept — nothing here sends anything.
 */
export async function draftTakedownAction(form: FormData): Promise<void> {
  const playbookId = text(form, "playbookId");
  await act(
    form,
    () =>
      post("/takedowns/draft", {
        caseId: text(form, "caseId"),
        playbookId: playbookId || null,
        useAgent: form.get("useAgent") !== "0",
      }),
    "&act=draft",
  );
}

/** Edit a draft's wording before it goes for approval. */
export async function editDraftAction(form: FormData): Promise<void> {
  await act(
    form,
    () =>
      patch(`/takedowns/${id(form, "takedownId")}`, {
        subject: text(form, "subject"),
        body: text(form, "body"),
      }),
    `&act=modify&id=${id(form, "takedownId")}`,
  );
}

/** Put a draft into the approval queue, notifying the approvers. */
export async function requestApprovalAction(form: FormData): Promise<void> {
  await act(form, () =>
    post(`/takedowns/${id(form, "takedownId")}/request-approval`),
  );
}

/**
 * Approve a draft (AC-M3-02, AC-M3-03).
 *
 * The note is optional and the refusals are not: an analyst is refused by
 * role, and an approver is refused on their own draft where the tenant
 * requires four eyes. Both come from the takedown service, so they hold for
 * any caller — this action included, whatever the button looked like.
 */
export async function approveTakedownAction(form: FormData): Promise<void> {
  await act(form, () =>
    post(`/takedowns/${id(form, "takedownId")}/approve`, {
      note: text(form, "note"),
    }),
  );
}

/** Return a draft to its author with a reason, which the endpoint requires. */
export async function rejectTakedownAction(form: FormData): Promise<void> {
  await act(
    form,
    () =>
      post(`/takedowns/${id(form, "takedownId")}/reject`, {
        reason: text(form, "reason"),
      }),
    `&act=reject&id=${id(form, "takedownId")}`,
  );
}

/**
 * Send an approved takedown to the provider.
 *
 * `sandbox` is left unsent unless the form says otherwise, so the draft's own
 * flag decides. That default is deliberate on the server: the one that cannot
 * email a real abuse desk during a demonstration.
 */
export async function submitTakedownAction(form: FormData): Promise<void> {
  const sandbox = form.get("sandbox");
  await act(form, () =>
    post(`/takedowns/${id(form, "takedownId")}/submit`, {
      sandbox: sandbox === null ? null : sandbox === "1",
    }),
  );
}

/**
 * Escalate a submission a provider has not acted on.
 *
 * The reason is a query parameter rather than a body field because that is
 * how the endpoint declares it — a bare `str` argument on the handler.
 */
export async function escalateTakedownAction(form: FormData): Promise<void> {
  await act(
    form,
    () =>
      post(`/takedowns/${id(form, "takedownId")}/escalate`, undefined, {
        reason: text(form, "reason"),
      }),
    `&act=escalate&id=${id(form, "takedownId")}`,
  );
}

/* ── Inbound correspondence ────────────────────────────────────────────── */

/**
 * Say what an ambiguous provider reply meant (AC-M3-08).
 *
 * The classifier routes what it will not guess at, and a person decides. The
 * decision is not cosmetic: the chosen intent is recorded as that analyst's
 * reading and is passed to the takedown as a provider response, so "content
 * removed" moves the takedown where an acknowledgement does not.
 */
export async function resolveReplyAction(form: FormData): Promise<void> {
  await act(
    form,
    () =>
      post(`/notifications/messages/${id(form, "messageId")}/resolve`, {
        intent: text(form, "intent"),
        note: text(form, "note"),
      }),
    `&act=interpret&id=${id(form, "messageId")}`,
  );
}

/* ── The escalation ────────────────────────────────────────────────────── */

/**
 * Decide an identity-exploitation escalation from the console (FR-ESC-04).
 *
 * Three outcomes, and `modified` is the one that needs words: it records what
 * the responder changed about the proposed action, so the decision is
 * readable later without reconstructing it from the case timeline. Approving
 * or cancelling needs no text, and the note stays optional for both.
 */
export async function decideEscalationAction(form: FormData): Promise<void> {
  const outcome = text(form, "outcome");
  await act(
    form,
    () =>
      post(`/escalations/${id(form, "escalationId")}/decide`, {
        outcome,
        modification: text(form, "modification"),
        note: text(form, "note"),
      }),
    `&act=escalate-${outcome}&id=${id(form, "escalationId")}`,
  );
}

/**
 * Raise an escalation for a case (FR-ESC-01).
 *
 * Approver-only, and not merely a status change: it notifies named response
 * contacts out of hours and starts a hold timer. `holdMinutes` is left to the
 * tenant's configured window unless the form overrides it.
 */
export async function raiseEscalationAction(form: FormData): Promise<void> {
  const hold = Number(text(form, "holdMinutes"));
  await act(
    form,
    () =>
      post("/escalations/raise", {
        caseId: text(form, "caseId"),
        proposedAction: text(form, "proposedAction"),
        holdMinutes: Number.isFinite(hold) && hold > 0 ? Math.trunc(hold) : null,
      }),
    "&act=raise",
  );
}
