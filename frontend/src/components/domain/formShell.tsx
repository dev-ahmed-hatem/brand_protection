import Link from "next/link";
import type { Locale, T } from "@/i18n";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  cn,
  FieldLabel,
  Note,
  Textarea,
} from "@/components/ui/primitives";

/* ─────────────────────────────────────────────────────────────────────────
 * The frame a form wears, with nothing domain-specific in it.
 *
 * Two shapes, and the choice between them is about whether the decision
 * needs words.
 *
 *  1. A decision that is complete in itself — approve, submit, assign to me,
 *     revoke this session — is an `ActionButton`: a one-control <form>
 *     posting straight to a server action.
 *
 *  2. A decision that carries a reason, a password or a rewritten message is
 *     a panel, opened by a link that puts `?act=…` in the URL. The server
 *     renders the form; submitting posts it. No client state is involved,
 *     which is why it survives a reload, is linkable, and works with
 *     scripting off — the same property the sign-in flow is built around.
 *
 * The URL is the panel state deliberately. An approver interrupted
 * mid-rejection can come back to the link; a colleague can be sent it; and
 * an action refused by the server reopens the panel it came from with the
 * refusal stated beside the control, because the redirect carries both.
 *
 * These lived in `actions.tsx` while the case lifecycle was the only thing
 * wired. They are here because the account screens need the identical
 * frame, and a second copy of it would drift — a panel that closes
 * differently on one screen reads as a different kind of thing.
 *
 * Nothing here authorises anything. `disabled` and a missing button are
 * both cosmetic; every endpoint re-checks on the call (FR-RBAC-02).
 * ───────────────────────────────────────────────────────────────────────── */

/** The two fields every form in this convention carries.
 *
 *  A server action has no route params, so the locale cannot be inferred and
 *  travels in the post. `return` travels too, and is checked against an
 *  allowlist on the way out rather than trusted — see `safeBack`. */
export function Context({ locale, back }: { locale: Locale; back: string }) {
  return (
    <>
      <input type="hidden" name="locale" value={locale} />
      <input type="hidden" name="return" value={back} />
    </>
  );
}

/**
 * A single button that posts to a server action.
 *
 * `display: contents` on the form so it does not become a box in the middle
 * of a button row — the button itself is laid out by the row's flex,
 * exactly as it was before it had a form around it.
 */
export function ActionButton({
  action,
  fields,
  locale,
  back,
  label,
  variant = "default",
  size = "sm",
  disabled,
  title,
}: {
  action: (form: FormData) => Promise<void>;
  fields: Record<string, string>;
  locale: Locale;
  back: string;
  label: string;
  variant?: "default" | "primary" | "quiet" | "subtle" | "danger";
  size?: "sm" | "md" | "lg";
  disabled?: boolean;
  title?: string;
}) {
  return (
    <form action={action} className="contents">
      <Context locale={locale} back={back} />
      {Object.entries(fields).map(([name, value]) => (
        <input key={name} type="hidden" name={name} value={value} />
      ))}
      <Button type="submit" variant={variant} size={size} disabled={disabled} title={title}>
        {label}
      </Button>
    </form>
  );
}

/** Opens a panel by putting `?act=…` on the current page. */
export function ActionLink({
  children,
  href,
  variant = "default",
  title,
}: {
  children: React.ReactNode;
  href: string;
  variant?: "default" | "primary" | "danger";
  /** Native tooltip, as `ActionButton` already takes. For a control whose
   *  label is short enough to be ambiguous next to its neighbours — "Scan
   *  now" beside "Add an asset" — where the full sentence belongs in the
   *  panel the link opens rather than in the header it sits in. */
  title?: string;
}) {
  const tone = {
    default:
      "border-border bg-surface text-ink shadow-xs hover:border-border-strong hover:bg-sunken",
    primary: "border-transparent bg-accent text-accent-on shadow-sm hover:bg-accent-hover",
    danger: "border-crit/30 bg-crit-subtle text-crit-ink hover:border-crit/60",
  }[variant];

  return (
    <Link
      href={href}
      title={title}
      className={cn(
        "tap press t-fast inline-flex h-7 items-center justify-center gap-1.5 whitespace-nowrap rounded-sm border px-2.5 text-body font-medium",
        tone,
      )}
    >
      {children}
    </Link>
  );
}

/** The frame every panel shares: what is being decided, and a way out that
 *  is a link rather than a script, so Escape-by-Back works. */
export function Panel({
  title,
  hint,
  closeHref,
  t,
  error,
  children,
}: {
  title: string;
  hint?: string;
  closeHref: string;
  t: T;
  error?: string;
  children: React.ReactNode;
}) {
  return (
    <Card className="border-accent-border">
      <CardHead
        title={title}
        caption={hint}
        dense
        trailing={
          <Link
            href={closeHref}
            className="text-body font-medium text-ink-3 hover:text-ink hover:underline"
          >
            {t("actions.close")}
          </Link>
        }
      />
      <CardBody className="flex flex-col gap-4 px-5 py-4">
        {error ? <Note tone="bad">{error}</Note> : null}
        {children}
      </CardBody>
    </Card>
  );
}

/** The row every panel ends with. */
export function Submit({
  label,
  t,
  closeHref,
  variant = "primary",
}: {
  label: string;
  t: T;
  closeHref: string;
  variant?: "primary" | "danger";
}) {
  return (
    <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3.5">
      <Button type="submit" variant={variant}>
        {label}
      </Button>
      <Link
        href={closeHref}
        className="px-1 text-body font-medium text-ink-3 hover:text-ink hover:underline"
      >
        {t("common.cancel")}
      </Link>
    </div>
  );
}

/** A reason field. Separate because several panels need the identical one,
 *  and the hint — that it is read back in the client report — is the part
 *  that makes people write a usable sentence rather than "fp".
 *
 *  `hint` overrides that sentence for the few reasons that go somewhere
 *  else: a rejected agent proposal's note is never shown to a client, it
 *  feeds the evaluation set, and telling the writer it will be read by the
 *  client is both wrong and the kind of wrong that changes what they write. */
export function Reason({
  t,
  name = "reason",
  label,
  hint,
  required = true,
  rows = 3,
  value,
}: {
  t: T;
  name?: string;
  label?: string;
  hint?: string;
  required?: boolean;
  rows?: number;
  value?: string;
}) {
  return (
    <label className="flex flex-col gap-1.5">
      <FieldLabel hint={hint ?? t("actions.reasonHint")}>
        {label ?? t("actions.reason")}
      </FieldLabel>
      <Textarea name={name} rows={rows} required={required} value={value} maxLength={2000} />
    </label>
  );
}
