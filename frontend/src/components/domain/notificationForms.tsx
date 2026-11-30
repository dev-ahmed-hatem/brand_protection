import type { Locale } from "@/i18n";
import { Button } from "@/components/ui/primitives";
import { Context } from "@/components/domain/formShell";
import { markNotificationsReadAction } from "@/lib/notificationActions";

/* ─────────────────────────────────────────────────────────────────────────
 * Marking notifications read (FR-COM-10).
 *
 * One control in two sizes, because there is one decision in two scopes:
 * this row, or everything the viewer is looking at.
 *
 * It is not `ActionButton` for a mechanical reason worth knowing before
 * reaching for that helper again: its `fields` is a flat record, so it can
 * post one value per name, and this form posts a repeated `ids`. Everything
 * else about it is the same shape — a one-control `<form>` carrying the
 * locale and the return path, no client state, works with scripting off.
 *
 * `ids` omitted entirely is not the same as `ids` empty. Omitted means every
 * unread notification this user has, including the ones past the fifty the
 * page fetched; that is the endpoint's own optional parameter and the only
 * way to reach them. The screen decides which it means and labels the button
 * to match, because the two differ in a way nobody can undo — a notification
 * has no unread switch, since `read_at` is a timestamp rather than a flag.
 * ───────────────────────────────────────────────────────────────────────── */

export function MarkReadButton({
  ids,
  label,
  locale,
  back,
  disabled,
  title,
  size = "sm",
  variant = "default",
}: {
  /** The rows to mark, or null for every unread notification. */
  ids: string[] | null;
  label: string;
  locale: Locale;
  back: string;
  disabled?: boolean;
  title?: string;
  size?: "sm" | "md";
  variant?: "default" | "quiet";
}) {
  return (
    <form action={markNotificationsReadAction} className="contents">
      <Context locale={locale} back={back} />
      {ids?.map((id) => <input key={id} type="hidden" name="ids" value={id} />)}
      <Button type="submit" size={size} variant={variant} disabled={disabled} title={title}>
        {label}
      </Button>
    </form>
  );
}
