"use server";

/* Marking your own notifications read (FR-COM-10).
 *
 * One endpoint, `POST /notifications/read`, and it takes an optional list of
 * ids: with ids it marks those, without it marks every unread notification
 * the signed-in user has. Both forms are used here, and which one a press
 * sends is the only interesting decision on this screen.
 *
 * **"Mark all read" has to mean what the viewer is looking at.** The list is
 * filterable by kind and by unread, and it is paged at fifty. A single button
 * that always posted no ids would, from a screen showing six escalations,
 * also mark read the twenty approvals the viewer has not looked at — and
 * there is no way back: a notification has no unread switch, because the
 * endpoint only ever moves a row in one direction.
 *
 * So the screen sends ids whenever it is showing a subset, and the label says
 * which it is doing. Unfiltered, the press is "mark all read" and posts
 * nothing, which correctly reaches beyond the fifty rows fetched. Filtered by
 * kind, it posts the ids on screen and says so. The unread filter alone is
 * not a subset — it hides read rows, and those are already read.
 *
 * **No id is trusted.** The endpoint filters on `recipient=user` before it
 * filters on the ids, so a posted id belonging to somebody else matches
 * nothing. This layer sends what the page rendered and does not re-check it;
 * the check that matters is the one on the server, and it is already there.
 *
 * There is no "mark unread". The column is a timestamp, not a flag, and
 * inventing a way to clear it would make the audit question this screen
 * answers — when did this person see this — unanswerable.
 */

import { redirect } from "next/navigation";
import { post } from "./api";
import { failure, localeOf, safeBack } from "./formResult";

/** Where a notification action may return the viewer to.
 *
 *  One screen, and the query is the view: the kind filter and the unread
 *  filter both live there, so marking six escalations read lands back on the
 *  same six-escalation view rather than on an unfiltered list. */
function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [`/${locale}/console/notifications`],
    `/${locale}/console/notifications`,
  );
}

const list = (form: FormData, field: string) =>
  form.getAll(field).map((v) => String(v).trim()).filter(Boolean);

/**
 * Mark notifications read.
 *
 * `ids` absent means every unread one, which is what the endpoint's own
 * optional parameter means and the only way to reach past the fifty rows the
 * page fetched. The screen decides which of the two this is and renders a
 * label to match; this layer just forwards the choice.
 *
 * A press that marks nothing is not an error. Two tabs open on the same
 * screen, or a double press, make the second call a no-op — the endpoint
 * filters on `read_at__isnull=True` — and landing back on the list with a
 * zero count is the honest result rather than a refusal to explain.
 */
export async function markNotificationsReadAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const ids = list(form, "ids");

  try {
    await post("/notifications/read", ids.length ? { ids } : {});
  } catch (error) {
    redirect(failure(back, error));
  }

  redirect(back);
}
