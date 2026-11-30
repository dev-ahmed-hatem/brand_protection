"use server";

/* Platform operations that are a verb rather than a setting.
 *
 * The platform settings screen reports configuration it cannot change:
 * session lifetimes, the retention period, the MFA floor and the rest are
 * read from the running process, set by environment configuration and a
 * settings module under version control. There is deliberately no endpoint
 * that writes them — a session policy somebody can lower from a web page is
 * not much of a session policy.
 *
 * What is left on that screen is this: things that happen rather than
 * things that are — re-checking the abuse mailboxes, and sending yourself a
 * notification to prove the channel carries one.
 */

import { redirect } from "next/navigation";
import { post } from "./api";
import { failure, localeOf, safeBack } from "./formResult";

function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [`/${locale}/console/settings`, `/${locale}/console/operations`],
    `/${locale}/console/settings`,
  );
}

/**
 * Re-check SPF, DKIM and DMARC on the operator's abuse mailboxes.
 *
 * Deliverability is not cosmetic for this product: a takedown request that
 * lands in a provider's spam folder is a takedown that did not happen. The
 * pass states on screen are as old as the last check, so a button that
 * re-runs it is the difference between reporting a fact and reporting a
 * memory.
 *
 * Requires `platform.configure`, which only super_admin holds — an
 * operator_admin configures tenants, not the platform. The endpoint checks
 * for itself, so the disabled button is a courtesy (FR-RBAC-02).
 */
export async function verifyMailboxesAction(form: FormData): Promise<void> {
  const back = returnTo(localeOf(form), form);

  try {
    await post("/notifications/mailboxes/verify");
  } catch (error) {
    redirect(failure(back, error));
  }

  redirect(back);
}

/**
 * Send the signed-in user a notification, to prove the channel works.
 *
 * To yourself, with no recipient field, and that is the whole design. A test
 * notification that could be aimed at somebody else is a way to send mail
 * from this platform to an arbitrary address with none of the controls that
 * govern the real ones, and the endpoint takes no recipient for that reason.
 *
 * It proves more than it looks like it does. `notify` writes the in-app row
 * and sends the email through the same transport a takedown goes out on, so
 * a notification that arrives in the bell and not in the inbox has located
 * the fault precisely — which is why the notification row carries
 * `emailedAt` and the screen shows it.
 *
 * `operations.view`, which every operator role holds: being able to check
 * that your own alerts reach you is not an administrative privilege.
 */
export async function sendTestNotificationAction(form: FormData): Promise<void> {
  const back = returnTo(localeOf(form), form);

  try {
    await post("/notifications/test");
  } catch (error) {
    redirect(failure(back, error));
  }

  redirect(back);
}
