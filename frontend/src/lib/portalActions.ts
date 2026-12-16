"use server";

/* The three things a client may write.
 *
 * A tenant user reads the portal. They do not triage, draft, approve or
 * submit — those are the operator's work, and the portal's case view has
 * them stripped out server-side rather than hidden client-side. What is
 * left is a short list, and it is short for a reason worth stating: these
 * are the places where the client knows something the operator does not.
 *
 *   · A comment. The client can say "this is our own campaign microsite,
 *     not an impersonation", which no amount of detection can work out.
 *   · Confirming remediation (FR-POR-06, FR-POR-08). The operator observes
 *     that a page stopped responding; the client confirms the content is
 *     actually gone. Those are different claims, and the second is the one
 *     a removal rate should be built from.
 *   · Classifying a discovered host (FR-EASM-03, FR-POR-06). We find a
 *     subdomain on the client's own certificate; only the client can say
 *     whether it is theirs, a supplier's, or nothing to do with them.
 *
 * All three go to `/portal/...`, never to the operator endpoints that do the
 * same job. The portal router resolves the tenant from the session rather
 * than from the request, so a client cannot reach another tenant's case by
 * naming its id — and that property is why these cannot simply reuse
 * `caseActions.ts`, whose endpoints take an operator's cross-tenant scope.
 *
 * The classification is the clearest case of why the duplication is real
 * rather than tidy-minded: the operator endpoint for it requires
 * `asset.configure`, which is super_admin and operator_admin only, so a
 * client_admin pressing the portal's own button would be refused on every
 * press. It is served under `asset.classify_own` instead — the right to say
 * whether a host is yours, and nothing else about what is monitored.
 */

import { redirect } from "next/navigation";
import { del, post } from "./api";
import { failure, localeOf, safeBack } from "./formResult";

/** The portal, and only the portal. */
function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [`/${locale}/portal/cases`, `/${locale}/portal/assets`, `/${locale}/portal`],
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

/**
 * Classify a host we discovered (FR-POR-06).
 *
 * The inventory is built passively, from certificate transparency and DNS.
 * That tells us a hostname exists under a domain the client owns; it does
 * not tell us whether the client runs it, a supplier runs it on their
 * behalf, or somebody parked it years ago and forgot. Only they know, and
 * confirming is what adds the host to the allowlist so it never raises a
 * false positive again (AC-M2-05). The screen says so, because otherwise
 * this is unpaid data entry.
 *
 * One press per row rather than a save button over the table. A client works
 * through these a few at a time between other things, and a form that loses
 * eleven decisions because the twelfth was wrong is a form people abandon.
 *
 * The four names are a `Literal` on the server, so a value this did not
 * offer is a 422 rather than a silently stored string.
 */
export async function portalClassifyAssetAction(form: FormData): Promise<void> {
  const back = returnTo(localeOf(form), form);
  const id = encodeURIComponent(String(form.get("discoveredId") ?? ""));

  try {
    await post(`/portal/assets/discovered/${id}/classify`, {
      classification: String(form.get("classification") ?? "").trim(),
    });
  } catch (error) {
    redirect(failure(back, error, `&id=${id}`));
  }

  redirect(back);
}

/* ── Self-service configuration (FR-TEN-07) ────────────────────────────── */

/*
 * Three more writes arrive with the self-service tier, and they extend the
 * list above rather than contradicting it. The reasoning is the same: these
 * are places where the client knows something the operator does not.
 *
 *   · Which domain is theirs. A client who registered themselves has not
 *     spoken to anybody; nobody else can name the domain they came here to
 *     protect.
 *   · Which domain is no longer worth watching.
 *   · Who authorised them to act on the brand (FR-TEN-06). This is the one
 *     that unblocks takedown submission, and it is the step the first-run
 *     checklist exists to get finished — not because it is an obstacle, but
 *     because we cannot file against a brand we cannot show we were
 *     authorised to represent.
 *
 * Like the three above, each goes to `/portal/...` under `asset.manage_own`
 * rather than to the operator endpoint that does the same job under
 * `asset.configure`, which no tenant role holds.
 */

/** The onboarding checklist as well as the assets screen. */
function returnToSetup(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [
      `/${locale}/portal/onboarding`,
      `/${locale}/portal/assets`,
      `/${locale}/portal/settings`,
    ],
    `/${locale}/portal/onboarding`,
  );
}

/** Register a domain or a brand term to be monitored. */
export async function portalAddAssetAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnToSetup(locale, form);
  const value = String(form.get("value") ?? "").trim();

  try {
    await post("/portal/assets", {
      value,
      assetType: String(form.get("assetType") ?? "domain"),
      label: String(form.get("label") ?? "").trim(),
    });
  } catch (error) {
    /* The value travels back so a refusal — a typo, a duplicate, a package
       limit — reopens a form that still has it in. */
    redirect(
      failure(back, error, `&act=asset&value=${encodeURIComponent(value)}`),
    );
  }

  redirect(back);
}

/** Stop monitoring something. Deactivated, never deleted. */
export async function portalRemoveAssetAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnToSetup(locale, form);
  const assetId = encodeURIComponent(String(form.get("assetId") ?? ""));

  try {
    await del(`/portal/assets/${assetId}`);
  } catch (error) {
    redirect(failure(back, error, `&act=remove&id=${assetId}`));
  }

  redirect(back);
}

/**
 * Lodge the authority to act on the brand (FR-TEN-06).
 *
 * The hash is the field that makes the record worth having: a reference
 * without one identifies a document nobody can confirm they are looking at.
 * It is optional because a client who has the document and not its digest
 * should not be blocked on computing one, and the screen says what it is for.
 */
export async function portalBrandAuthorisationAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnToSetup(locale, form);
  const field = (name: string) => String(form.get(name) ?? "").trim();

  try {
    await post("/portal/brand-authorisation", {
      authorisingParty: field("authorisingParty"),
      authorisingPartyAr: field("authorisingPartyAr"),
      documentName: field("documentName"),
      documentSha256: field("documentSha256").toLowerCase(),
      effectiveFrom: field("effectiveFrom"),
      expiresAt: field("expiresAt") || null,
    });
  } catch (error) {
    redirect(failure(back, error, "&act=authorisation"));
  }

  redirect(back);
}
