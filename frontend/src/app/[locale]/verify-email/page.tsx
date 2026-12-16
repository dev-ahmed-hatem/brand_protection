import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { resendVerificationAction, verifyEmailAction } from "@/lib/auth";
import { Button, FieldLabel, Input, Note } from "@/components/ui/primitives";
import { AuthFootLink, AuthShell } from "@/components/chrome/authShell";

/* Two screens in one route, decided by whether a token is present.
 *
 *   · **No token** — the "check your email" state, reached straight after
 *     registering. It carries the resend control, because the single most
 *     common thing to go wrong with a verification email is that it does not
 *     arrive.
 *   · **A token** — the confirmation step, reached from the link.
 *
 * The second is a button rather than an automatic submit, and that is
 * deliberate. Mail clients and antivirus scanners prefetch links; a page that
 * provisioned a tenant on GET would do it when a scanner looked, and the
 * person would then arrive at a screen saying their link was already used.
 * (Verification is idempotent on the server, so this is a matter of what the
 * client sees rather than of data — but what they see is the whole point of a
 * confirmation screen.) A POST from a button is also what lets the action mint
 * a session, which a render cannot.
 */

export const instant = false;

export default async function VerifyEmailPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{
    token?: string;
    sent?: string;
    again?: string;
    error?: string;
    m?: string;
    mAr?: string;
  }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();

  const { token, sent, again, error, m, mAr } = await searchParams;
  const t = makeT(locale);
  const message = locale === "ar" ? mAr || m : m;

  if (token) {
    return (
      <AuthShell
        locale={locale}
        t={t}
        title={t("verify.confirmTitle")}
        subtitle={t("verify.confirmSubtitle")}
      >
        {error ? <Note tone="bad">{message || t("verify.failed")}</Note> : null}

        <form action={verifyEmailAction} className="flex flex-col gap-4">
          <input type="hidden" name="locale" value={locale} />
          <input type="hidden" name="token" value={token} />
          <Button
            type="submit"
            variant="primary"
            size="lg"
            className="w-full justify-center"
          >
            {t("verify.confirmCta")}
          </Button>
        </form>

        <AuthFootLink href={`/${locale}/login`}>{t("auth.backToSignIn")}</AuthFootLink>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      locale={locale}
      t={t}
      title={t("verify.sentTitle")}
      subtitle={sent ? t("verify.sentTo", { email: sent }) : t("verify.sentSubtitle")}
      below={<Note tone="neutral">{t("verify.spamNote")}</Note>}
    >
      {again ? <Note tone="good">{t("verify.resent")}</Note> : null}

      {/* The resend control. Capped server-side at three sends per
          registration, and the answer does not change once that is reached —
          an endpoint that mails an address the caller named is a way to have
          us mail somebody repeatedly if it is not bounded. */}
      <form action={resendVerificationAction} className="flex flex-col gap-3">
        <input type="hidden" name="locale" value={locale} />
        <div className="flex flex-col gap-1.5">
          <FieldLabel>{t("register.email")}</FieldLabel>
          <Input
            name="email"
            type="email"
            value={sent}
            required
            mono
            autoComplete="email"
            className="h-10"
          />
        </div>
        <Button type="submit" size="lg" className="w-full justify-center">
          {t("verify.resendCta")}
        </Button>
      </form>

      <AuthFootLink href={`/${locale}/login`}>{t("auth.backToSignIn")}</AuthFootLink>
    </AuthShell>
  );
}
