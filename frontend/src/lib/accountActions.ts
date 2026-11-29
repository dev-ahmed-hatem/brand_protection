"use server";

/* Your own account, as server actions.
 *
 * The screens behind these are the operator console's profile and settings
 * and the client portal's equivalents. All four post to the same `/me`
 * endpoints, because an account is an account: the console and the portal
 * differ in what they are allowed to do to *other* people, not in how a
 * person edits their own name.
 *
 * The second factor is not here. Enrolling, confirming and disabling it live
 * in `security.ts`, which predates this file and carries the recovery-code
 * cookie — the one thing on the account screens that cannot travel in a
 * query string.
 *
 * Same shape as the rest of the write path: a plain `<form action={…}>`, a
 * redirect carrying `?error=` on failure, `?act=` standing in for client
 * state. Nothing here decides anything — the endpoints refuse a locked
 * notification, a wrong current password and a policy-breaking new one
 * regardless of what the form looked like (FR-RBAC-02).
 */

import { redirect } from "next/navigation";
import { del, patch, post } from "./api";
import { failure, localeOf, refuse, safeBack, swapLocale } from "./formResult";
import { isLocale } from "@/i18n";

/** The four account screens, and nothing else.
 *
 *  Narrow on purpose: these actions change the signed-in user, so a crafted
 *  `return` sending someone to a page of their choosing after a successful
 *  password change is worth refusing cheaply. */
function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [
      `/${locale}/console/profile`,
      `/${locale}/console/settings`,
      `/${locale}/portal/profile`,
      `/${locale}/portal/settings`,
    ],
    `/${locale}/console/profile`,
  );
}

/** Call the API, then return to the screen the form came from. Never
 *  returns: both paths redirect. */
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

/* ── Who you are ───────────────────────────────────────────────────────── */

/**
 * Update your own name, language and timezone.
 *
 * Role, scope and tenant are not here and not on the form: an endpoint that
 * accepted a role from the account's own owner would be a privilege
 * escalation path, so the screen shows the role locked with the reason
 * stated rather than offering a control the server would have to refuse.
 *
 * The language field is the interesting one. It is a stored preference —
 * what the next sign-in and every emailed report use — but the language on
 * screen right now comes from the URL, so saving "العربية" and staying on
 * an English page would look like the save had failed. So a changed
 * language redirects to the same screen under the new prefix: the
 * preference and the view agree, which is what the user meant by choosing
 * it.
 */
export async function updateProfileAction(form: FormData): Promise<void> {
  const submittedIn = localeOf(form);
  const back = returnTo(submittedIn, form);
  /* Not `locale`: every form in this convention carries a hidden `locale`
     naming the page it was submitted from, and `FormData.get` returns the
     first input with a given name. Sharing the name meant the stored
     preference silently became whichever language the user happened to be
     reading the page in. */
  const chosen = text(form, "preferredLocale");

  try {
    await patch("/me", {
      name: text(form, "name") || null,
      nameAr: text(form, "nameAr") || null,
      locale: isLocale(chosen) ? chosen : null,
      timezone: text(form, "timezone") || null,
    });
  } catch (error) {
    redirect(failure(back, error, "&act=identity"));
  }

  redirect(isLocale(chosen) ? swapLocale(back, chosen) : back);
}

/**
 * Change your own password.
 *
 * Three fields, and the third is this layer's own business: the backend
 * takes a current and a new password and has no opinion about confirmation,
 * because confirmation is a defence against a typo in a field nobody can
 * read back. A mistyped new password would be accepted, hashed, and
 * discovered at the next sign-in — so the two copies are compared here and
 * a mismatch is refused without a round trip.
 *
 * Everything else is the server's: whether the current password is right,
 * and whether the new one satisfies the configured policy — twelve
 * characters, not a common password, not all digits, not a variation on
 * your own email. Those refusals come back in the backend's own words,
 * which name the rule that was broken.
 *
 * Succeeding ends the user's other sessions and spares this one, so the
 * screen they return to is still signed in and the session table below is
 * visibly shorter.
 */
export async function changePasswordAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const panel = "&act=password";

  /* Not trimmed. A leading or trailing space is a legitimate part of a
     password, and silently stripping it would make the stored password
     differ from the one the user believes they chose. */
  const current = String(form.get("currentPassword") ?? "");
  const next = String(form.get("newPassword") ?? "");
  const again = String(form.get("confirmPassword") ?? "");

  if (next !== again) {
    redirect(
      refuse(
        back,
        "The two new passwords do not match.",
        "كلمتا المرور الجديدتان غير متطابقتين.",
        panel,
      ),
    );
  }

  await act(
    form,
    () => post("/me/change-password", { currentPassword: current, newPassword: next }),
    panel,
  );
}

/* ── Where you are signed in ───────────────────────────────────────────── */

/**
 * End one other session.
 *
 * The current one is never offered: a row that looks like the five around it
 * and signs you out of the screen you are reading is a trap, and "sign out"
 * already lives in the account menu where it is expected. The endpoint
 * refuses it too, so the omission is not the control.
 */
export async function revokeSessionAction(form: FormData): Promise<void> {
  await act(form, () =>
    del(`/me/sessions/${encodeURIComponent(text(form, "sessionId"))}`),
  );
}

/** End every session but this one. The usual reason for pressing it is a
 *  device that is no longer in the owner's hands, so it is immediate and
 *  takes no confirmation step that would slow that down. */
export async function revokeOtherSessionsAction(form: FormData): Promise<void> {
  await act(form, () => post("/me/sessions/revoke-others"));
}

/* ── What you get told about ────────────────────────────────────────────── */

/**
 * Turn one notification channel on or off for one event type (FR-COM-10).
 *
 * The form posts the value it wants, not a toggle instruction — `on=0` for
 * a switch that is currently on — so pressing it twice is idempotent rather
 * than a race between two renders of the same row.
 *
 * Some rows cannot be switched off at all: a takedown that has been
 * rejected, an escalation that is expiring. The server refuses those by key
 * (`set_preference`), and the screen draws them locked with the reason
 * beside them, so the refusal is something the user reads rather than
 * discovers.
 */
export async function setNotificationPreferenceAction(form: FormData): Promise<void> {
  const channel = text(form, "channel") === "email" ? "email" : "in_app";
  const on = text(form, "on") === "1";

  await act(form, () =>
    /* Query parameters, not a body: the endpoint declares `in_app` and
       `email` as bare arguments, so they are not camelised the way a schema
       field would be. */
    patch(
      `/me/notification-preferences/${encodeURIComponent(text(form, "key"))}`,
      undefined,
      { [channel]: on },
    ),
  );
}
