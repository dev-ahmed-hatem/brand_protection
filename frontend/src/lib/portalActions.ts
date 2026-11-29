"use server";

/* The two things a client may write.
 *
 * A tenant user reads the portal. They do not triage, draft, approve or
 * submit — those are the operator's work, and the portal's case view has
 * them stripped out server-side rather than hidden client-side. What is
 * left is a short list, and it is short for a reason worth stating: these
 * are the two places where the client knows something the operator does
 * not.
 *
 *   · A comment. The client can say "this is our own campaign microsite,
 *     not an impersonation", which no amount of detection can work out.
 *   · Confirming remediation (FR-POR-06, FR-POR-08). The operator observes
 *     that a page stopped responding; the client confirms the content is
 *     actually gone. Those are different claims, and the second is the one
 *     a removal rate should be built from.
 *
 * Both go to `/portal/...`, never to the operator endpoints that do the
 * same job. The portal router resolves the tenant from the session rather
 * than from the request, so a client cannot reach another tenant's case by
 * naming its id — and that property is why these cannot simply reuse
 * `caseActions.ts`, whose endpoints take an operator's cross-tenant scope.
 */

import { redirect } from "next/navigation";
import { post } from "./api";
import { failure, localeOf, safeBack } from "./formResult";

/** The portal, and only the portal. */
function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [`/${locale}/portal/cases`, `/${locale}/portal`],
    `/${locale}/portal/cases`,
  );
}

const caseId = (form: FormData) =>
  encodeURIComponent(String(form.get("caseId") ?? ""));

/**
 * Comment on your own case (FR-POR-07).
 *
 * There is no visibility choice here, unlike the operator's version of this
 * form. A client cannot write an internal note — the endpoint records every
 * tenant comment as client-visible whatever is sent, because the audience
 * for a client's own comment includes the client. Offering the choice and
 * ignoring it would be worse than not offering it.
 */
export async function portalCommentAction(form: FormData): Promise<void> {
  const back = returnTo(localeOf(form), form);
  const id = caseId(form);

  try {
    await post(`/portal/cases/${id}/comments`, { body: String(form.get("body") ?? "").trim() });
  } catch (error) {
    redirect(failure(back, error, "&act=comment"));
  }

  redirect(back);
}

/**
 * Confirm the content is gone (FR-POR-06).
 *
 * Offered only on a case the operator has already marked removed, which is
 * the sequence that makes it meaningful: the operator's observation first,
 * the client's confirmation second. The endpoint re-checks the state, so a
 * case someone advanced while this page was open is refused with the reason
 * rather than silently confirmed.
 *
 * One click, no panel. There is nothing to say — the whole content of the
 * decision is "yes, we have checked, it is gone" — and asking for a
 * sentence would get "ok" typed into a box.
 */
export async function portalConfirmRemediationAction(form: FormData): Promise<void> {
  const back = returnTo(localeOf(form), form);
  const id = caseId(form);

  try {
    await post(`/portal/cases/${id}/confirm-remediation`);
  } catch (error) {
    redirect(failure(back, error));
  }

  redirect(back);
}
