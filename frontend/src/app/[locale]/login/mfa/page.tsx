import { notFound, redirect } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { pendingUser } from "@/lib/data";
import { verifyMfaAction } from "@/lib/auth";
import { Button, FieldLabel, Input, Note } from "@/components/ui/primitives";
import { AuthDivider, AuthFootLink, AuthShell } from "@/components/chrome/authShell";
import { IconKey } from "@/components/chrome/icons";

/* The second factor (NFR-SEC-04).
 *
 * Reached with the password step passed and no session yet, so the account is
 * read from the pending sign-in rather than from `/me`. No pending sign-in
 * means somebody arrived here directly: they go back to the start instead of
 * being shown a code box that cannot succeed.
 *
 * Two things on this screen are deliberate rather than decorative:
 *
 *   · The lockout and audit behaviour is stated. Five failed codes lock the
 *     account for fifteen minutes and every attempt is recorded with its
 *     source address — saying so is cheap, and a client's GRC function will
 *     ask.
 *   · The security-key path is offered as a first-class choice. A hardware
 *     key resists phishing in a way a six-digit code cannot, which matters
 *     more than usual for a product whose users spend their day looking at
 *     credential-harvesting pages. It is disabled here because WebAuthn is
 *     not implemented in this deployment, and the button says so rather than
 *     disappearing. */

export const instant = false;

export default async function MfaPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ error?: string; m?: string; mAr?: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const { error, m, mAr } = await searchParams;
  const t = makeT(locale);

  const user = await pendingUser();
  if (!user) redirect(`/${locale}/login`);
  if (!user.mfaEnrolled) redirect(`/${locale}/login/mfa/enroll`);

  const message = locale === "ar" ? mAr || m : m;

  return (
    <AuthShell
      locale={locale}
      t={t}
      title={t("auth.mfaTitle")}
      subtitle={t("auth.mfaSubtitle")}
    >
      {error ? <Note tone="bad">{message || t("auth.signInFailed")}</Note> : null}

      {/* Who is signing in. Without it, a user with both an operator and a
          tenant account cannot tell which one the code is for. */}
      <div className="flex items-center gap-2.5 rounded-sm border border-border bg-sunken px-3 py-2.5">
        <span
          aria-hidden
          className="inline-flex size-8 shrink-0 items-center justify-center rounded-pill bg-accent-subtle font-mono text-meta font-semibold text-accent-text"
        >
          {user.initials}
        </span>
        <span className="flex min-w-0 flex-col leading-tight">
          <span className="truncate text-ui font-medium text-ink">
            {locale === "ar" ? user.nameAr : user.name}
          </span>
          <span className="ident truncate text-meta text-ink-3">{user.email}</span>
        </span>
      </div>

      <form action={verifyMfaAction} className="flex flex-col gap-4">
        <input type="hidden" name="locale" value={locale} />

        <label className="flex flex-col gap-1.5">
          <FieldLabel hint={t("login.mfaHint")}>{t("auth.mfaCode")}</FieldLabel>
          {/* `one-time-code` is what lets a phone offer the code from the
              notification, and numeric gives the right keyboard. The server
              strips spaces, because password managers insert them. */}
          <Input
            name="code"
            autoComplete="one-time-code"
            inputMode="numeric"
            required
            maxLength={9}
            placeholder="000 000"
            mono
            className="h-11 text-center text-head tracking-[0.3em]"
          />
        </label>

        <Button type="submit" variant="primary" size="lg" className="w-full justify-center">
          {t("auth.verify")}
        </Button>
      </form>

      <AuthDivider label={t("auth.orDivider")} />

      <Button disabled size="lg" className="w-full justify-center" title={t("auth.ssoNotConfigured")}>
        <IconKey className="size-4" />
        {t("auth.useSecurityKey")}
      </Button>

      <AuthFootLink href={`/${locale}/login`}>{t("auth.backToSignIn")}</AuthFootLink>

      <Note tone="neutral">{t("auth.mfaFailNote")}</Note>
    </AuthShell>
  );
}
