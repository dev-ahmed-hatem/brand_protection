"use server";

/* Account security, as server actions.
 *
 * The sign-in path lives in `auth.ts` because every step there mints or
 * rotates a session cookie. These four do not: the caller already has a
 * session, so they go through the ordinary API client and the only cookie
 * involved is the short-lived one carrying recovery codes to the screen
 * that shows them.
 *
 * Same shape as the rest of the product: a plain `<form action={...}>`, a
 * redirect carrying `?error=` on failure, and `?mfa=` in the query string
 * standing in for client state — so each step is linkable, survives a
 * reload and works with scripting off.
 *
 * None of these decides anything. Whether this account MAY turn a second
 * factor off is settled by `policy_requires_mfa` on the server, and the
 * endpoint refuses regardless of which button the screen drew (FR-RBAC-02).
 */

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { post } from "./api";
import type { MfaState } from "./data";
import { failure, localeOf, safeBack } from "./formResult";

/** Recovery codes between minting them and the one screen that shows them.
 *  Server-set, httpOnly, dropped as soon as they are acknowledged. The same
 *  reasoning as the enrolment path's cookie: a query string lands in browser
 *  history, in a referrer and in every proxy log on the way. */
const CODES_COOKIE = "bp_recovery_settings";

/** The page this form was submitted from.
 *
 *  Two screens share these actions — the operator console's profile and the
 *  client portal's — so the action cannot hard-code where to go back to.
 *  Allowing an arbitrary `return` would be an open redirect, so it is
 *  matched against the two sections that may use it. */
function safeReturn(locale: string, value: unknown): string {
  return safeBack(
    value,
    [`/${locale}/console/profile`, `/${locale}/portal/profile`],
    `/${locale}/console/profile`,
  );
}

/* ── Turning it on ─────────────────────────────────────────────────────── */

export interface SelfEnrolment {
  deviceId: string;
  secret: string;
  uri: string;
}

/**
 * Start — or resume — enrolling a second factor for the signed-in user.
 *
 * Read during render of the `?mfa=enrol` step, the way the sign-in path's
 * enrolment screen does. It is a POST, but the backend treats it as
 * resumable: reloading returns the same secret rather than minting a new one
 * and invalidating the code the user has just typed into their phone.
 */
export async function beginSelfEnrolment(): Promise<SelfEnrolment | null> {
  try {
    return await post<SelfEnrolment>("/me/mfa-devices");
  } catch {
    return null;
  }
}

export async function confirmSelfEnrolmentAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = safeReturn(locale, form.get("return"));
  const deviceId = String(form.get("deviceId") ?? "");
  /* Typed by hand or filled by a password manager; the server strips spaces
     too, but there is no reason to send them. */
  const code = String(form.get("code") ?? "").replace(/\s+/g, "");

  let codes: string[];
  try {
    const result = await post<{ recoveryCodes: string[] }>("/me/mfa-devices/confirm", {
      deviceId,
      code,
    });
    codes = result.recoveryCodes;
  } catch (error) {
    redirect(failure(back, error, "&mfa=enrol"));
  }

  const store = await cookies();
  store.set(CODES_COOKIE, JSON.stringify(codes), {
    httpOnly: true,
    sameSite: "strict",
    path: "/",
    maxAge: 60 * 15,
  });

  redirect(`${back}?mfa=codes`);
}

/** The codes, for the one screen that shows them. Empty once acknowledged,
 *  which is the truth of the situation: the server keeps keyed hashes and
 *  has no way to produce them again. */
export async function recoveryCodesOnce(): Promise<string[]> {
  const raw = (await cookies()).get(CODES_COOKIE)?.value;
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw) as unknown;
    return Array.isArray(parsed) ? parsed.map(String) : [];
  } catch {
    return [];
  }
}

export async function acknowledgeCodesAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = safeReturn(locale, form.get("return"));
  (await cookies()).delete(CODES_COOKIE);
  redirect(back);
}

/**
 * Issue a fresh set of recovery codes, retiring the unused old ones.
 *
 * Lands on the same `?mfa=codes` step the enrolment path ends on, through
 * the same httpOnly cookie, because it is the same screen showing the same
 * thing once: the codes are stored as keyed hashes and there is no second
 * chance to read them. Putting them in a query string instead would write
 * them to browser history, to a referrer header and to every proxy log on
 * the way.
 */
export async function reissueCodesAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = safeReturn(locale, form.get("return"));

  let codes: string[];
  try {
    const result = await post<{ recoveryCodes: string[] }>("/me/recovery-codes");
    codes = result.recoveryCodes;
  } catch (error) {
    redirect(failure(back, error));
  }

  const store = await cookies();
  store.set(CODES_COOKIE, JSON.stringify(codes), {
    httpOnly: true,
    sameSite: "strict",
    path: "/",
    maxAge: 60 * 15,
  });

  redirect(`${back}?mfa=codes`);
}

/* ── Turning it off ────────────────────────────────────────────────────── */

/**
 * Remove the second factor, for an account that is free to.
 *
 * The password travels because the endpoint requires it, and the endpoint
 * requires it because this is the one settings action that permanently
 * lowers an account's own defences — everything else on the screen can be
 * put back. The server also revokes the user's other sessions, so if this
 * was somebody who walked up to an unlocked browser, the owner finds
 * themselves signed out somewhere they will notice.
 */
export async function disableMfaAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = safeReturn(locale, form.get("return"));
  const password = String(form.get("password") ?? "");

  try {
    await post<MfaState>("/me/mfa/disable", { password });
  } catch (error) {
    redirect(failure(back, error, "&mfa=off"));
  }

  redirect(`${back}?mfaOff=1`);
}

/* ── The client's own floor ────────────────────────────────────────────── */

/**
 * Raise or lower a tenant's second-factor floor.
 *
 * Reachable by a client_admin for their own tenant — the same authority as
 * inviting and suspending their colleagues. Raising it compels every user in
 * the tenant to enrol at their next sign-in; lowering it disables nobody and
 * only returns the choice to each of them, which is why the screen states
 * that rather than leaving it to be discovered.
 */
export async function setTenantMfaPolicyAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = safeReturn(locale, form.get("return"));
  const tenantId = String(form.get("tenantId") ?? "");
  const required = form.get("required") === "1";

  try {
    await post(`/tenants/${encodeURIComponent(tenantId)}/mfa-policy`, { required });
  } catch (error) {
    /* `&mfa=policy` marks the refusal as this card's. The profile screens
       show an `?error=` on the two-factor card only when it carries an
       `mfa` marker, because every other action on those screens writes the
       same three keys. `mfaStep` does not recognise "policy", so it opens
       no step — the marker is only an owner's name on the message. */
    redirect(failure(back, error, "&mfa=policy"));
  }

  redirect(back);
}
