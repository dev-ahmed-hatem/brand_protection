"use server";

/* People, as server actions (FR-ADM-09).
 *
 * Two screens post here and they are not the same screen. The operator
 * console's user list administers everybody; the portal's administers one
 * tenant's own colleagues. They share these actions because the rules that
 * separate them are the server's, not the form's: a client_admin's
 * invitation is forced into their own tenant with a client role, and
 * `_assert_may_administer` refuses any attempt to reach across. Writing
 * that twice in TypeScript would be writing it once too often.
 *
 * Two refusals are worth knowing about before you press anything, and the
 * screens state both:
 *
 *   · You cannot change your own role. Self-elevation is the first thing a
 *     permission model has to refuse.
 *   · You cannot suspend your own account. Locking yourself out of the
 *     console is not an operation worth offering.
 */

import { redirect } from "next/navigation";
import { patch, post } from "./api";
import { failure, localeOf, safeBack } from "./formResult";

function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [`/${locale}/console/admin`, `/${locale}/portal/users`],
    `/${locale}/console/admin/users`,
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
 * Invite somebody, and hand back the link.
 *
 * The invitation link is returned to the screen rather than only emailed,
 * because the mail adapter in this deployment is mock-backed and delivers
 * nowhere — without it an invitation could be issued and never completed.
 * It travels in the query string, which is a deliberate difference from the
 * recovery-code path: a recovery code is a standing credential and belongs
 * in an httpOnly cookie, while an invitation link is single-use, expires in
 * a week, and has to be copied out of the page and sent to somebody by hand.
 *
 * Inviting an address that is already invited reissues rather than refusing
 * — that is what the "Resend invite" control does, and the superseded token
 * stops working.
 */
export async function inviteUserAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);

  /* Scope follows the tenant rather than being asked for separately. The
     endpoint refuses an operator that names a tenant and a portal user that
     does not, so two controls for one decision would be two controls that
     can disagree — and the disagreement is a 422 about a field the user was
     never shown. A form with no tenant field at all (the portal's) says its
     scope outright. */
  const tenantId = form.has("tenantId") ? text(form, "tenantId") : "";
  const scope = form.has("tenantId")
    ? tenantId
      ? "tenant"
      : "operator"
    : text(form, "scope") === "tenant"
      ? "tenant"
      : "operator";

  let result: { inviteToken: string; email: string };
  try {
    result = await post<{ inviteToken: string; email: string }>("/users", {
      email: text(form, "email"),
      name: text(form, "name"),
      nameAr: text(form, "nameAr"),
      role: text(form, "role"),
      scope,
      /* Null rather than empty: the endpoint refuses an operator that names
         a tenant, and "" is not nothing. */
      tenantId: scope === "tenant" ? tenantId || null : null,
    });
  } catch (error) {
    redirect(failure(back, error, "&act=invite"));
  }

  const query = new URLSearchParams({
    invited: result.email,
    token: result.inviteToken,
  });
  redirect(`${back}${back.includes("?") ? "&" : "?"}${query.toString()}`);
}

/** Change somebody's role. Refused on your own account by the server. */
export async function setRoleAction(form: FormData): Promise<void> {
  await act(
    form,
    () => patch(`/users/${id(form, "userId")}/role`, { role: text(form, "role") }),
    `&act=role&id=${id(form, "userId")}`,
  );
}

/**
 * Suspend an account.
 *
 * Immediate, and it ends their sessions: the usual reason for pressing it
 * is that somebody has left, and an account that stays signed in until its
 * session expires is an account that has not been suspended. The reason is
 * optional here and recorded where given.
 */
export async function suspendUserAction(form: FormData): Promise<void> {
  await act(
    form,
    () =>
      post(`/users/${id(form, "userId")}/suspend`, undefined, {
        reason: text(form, "reason"),
      }),
    `&act=suspend&id=${id(form, "userId")}`,
  );
}

/** Let a suspended account back in. They keep the password they had. */
export async function reactivateUserAction(form: FormData): Promise<void> {
  await act(form, () => post(`/users/${id(form, "userId")}/reactivate`));
}
