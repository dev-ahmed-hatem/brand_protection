import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { OPERATOR } from "@/lib/brand";
import { forgotPasswordAction } from "@/lib/auth";
import { Button, FieldLabel, Input, Note } from "@/components/ui/primitives";
import { AuthFootLink, AuthShell } from "@/components/chrome/authShell";

/* Password reset request.
 *
 * The screen deliberately does not say whether the address it was given
 * belongs to an account. Confirming that turns this form into an
 * enumeration oracle for operator staff accounts, which is a real risk for
 * a platform whose users are named in takedown correspondence. The note
 * states the reasoning out loud rather than leaving it to look like a vague
 * error message.
 *
 * `?sent` is read from the query string rather than held in client state, so
 * the confirmation view is reachable, linkable and needs no JavaScript —
 * the same pattern the tables use. */

/* Reads `?sent` from the query string, so it cannot be prerendered under
 * Cache Components. Blocking rather than streamed: the page is one card
 * and there is nothing useful to show ahead of it. */
export const instant = false;

export default async function ForgotPasswordPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ sent?: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const { sent } = await searchParams;
  const t = makeT(locale);
  const mailDomain = OPERATOR.reportsMailbox.split("@")[1];

  if (sent !== undefined) {
    return (
      <AuthShell
        locale={locale}
        t={t}
        title={t("auth.sentTitle")}
        subtitle={t("auth.sentBody")}
        below={<Note tone="neutral">{t("auth.sentNote")}</Note>}
      >
        {/* The link lands on /reset-password with a single-use token. It
            goes out through the mail adapter, which is a mock in this
            deployment — so it is written to the outbox the operator console
            shows rather than delivered. */}
        <AuthFootLink href={`/${locale}/login`}>{t("auth.backToSignIn")}</AuthFootLink>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      locale={locale}
      t={t}
      title={t("auth.forgotTitle")}
      subtitle={t("auth.forgotSubtitle")}
      below={<Note tone="neutral">{t("auth.sentNote")}</Note>}
    >
      <form action={forgotPasswordAction} className="flex flex-col gap-4">
        <input type="hidden" name="locale" value={locale} />
        <label className="flex flex-col gap-1.5">
          <FieldLabel>{t("login.email")}</FieldLabel>
          <Input
            name="email"
            type="email"
            autoComplete="username"
            required
            placeholder={`name@${mailDomain}`}
            className="h-10"
          />
        </label>

        <Button type="submit" variant="primary" size="lg" className="w-full justify-center">
          {t("auth.sendLink")}
        </Button>
      </form>

      <AuthFootLink href={`/${locale}/login`}>{t("auth.backToSignIn")}</AuthFootLink>
    </AuthShell>
  );
}
