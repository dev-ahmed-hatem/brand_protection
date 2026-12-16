import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { OPERATOR } from "@/lib/brand";
import { signInAction } from "@/lib/auth";
import { Button, FieldLabel, Input, Note } from "@/components/ui/primitives";
import { AuthDivider, AuthFootLink, AuthShell } from "@/components/chrome/authShell";
import { IconLock } from "@/components/chrome/icons";

/* Sign-in.
 *
 * A real sign-in: the form posts to a server action, which calls Django,
 * carries the session and CSRF cookies back, and sends the browser to
 * whichever step comes next — the console, the second factor, or first
 * enrolment. The backend decides which; this screen does not get to skip
 * ahead, because a sign-in that could skip the second factor would teach a
 * client exactly the wrong thing about this product.
 *
 * Two requirements are visible as requirements rather than promises:
 * multi-factor is mandatory for every operator account (NFR-SEC-04), and
 * single sign-on is a shipped capability this deployment has not configured
 * — a different statement from "not supported", so the button is disabled
 * and explained rather than hidden.
 *
 * The MFA note says "operator accounts" rather than "all accounts" because
 * that is now the actual policy: a client account is not compelled by this
 * deployment, and may turn a second factor on for itself from its profile.
 * See `policy_requires_mfa` on the backend.
 *
 * Failures arrive back as `?error=`, carrying the backend's own message in
 * both languages. No client state: the view is linkable, survives a reload
 * and works with scripting off. */

export const instant = false;

export default async function LoginPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{
    error?: string;
    m?: string;
    mAr?: string;
    email?: string;
    reset?: string;
    from?: string;
  }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const { error, m, mAr, email, reset, from } = await searchParams;
  const t = makeT(locale);
  const mailDomain = OPERATOR.reportsMailbox.split("@")[1];

  /* The backend's own wording, in the reader's language. It is more specific
     than anything this screen could invent — "locked for fifteen minutes"
     rather than "sign-in failed". */
  const message = locale === "ar" ? mAr || m : m;

  return (
    <AuthShell
      locale={locale}
      t={t}
      title={t("login.signIn")}
      subtitle={t("app.tagline")}
      /* Outside the form. Both of these are statements about the
         deployment, not steps in signing in, and keeping them below the
         fold of the form is what stops the column running past the
         viewport on a laptop. */
      below={
        <>
          <p className="text-body leading-relaxed text-ink-3">
            {t("auth.ssoNotConfigured")}
          </p>
          {/* Below the form rather than beside it. Most people reaching this
              screen already have an account; the ones who do not have come
              from the landing page and know the way back. */}
          <AuthFootLink href={`/${locale}/register`}>
            {t("login.noAccount")}
          </AuthFootLink>
        </>
      }
    >
      {reset ? <Note tone="good">{t("auth.resetDone")}</Note> : null}
      {error ? <Note tone="bad">{message || t("auth.signInFailed")}</Note> : null}

      <form action={signInAction} className="flex flex-col gap-4">
        <input type="hidden" name="locale" value={locale} />
        {/* Where the middleware turned them away from, so a deep link
            survives signing in. Validated again in the action. */}
        {from ? <input type="hidden" name="from" value={from} /> : null}

        <label className="flex flex-col gap-1.5">
          <FieldLabel>{t("login.email")}</FieldLabel>
          <Input
            name="email"
            type="email"
            autoComplete="username"
            required
            value={email}
            placeholder={`name@${mailDomain}`}
            className="h-10"
          />
        </label>

        <label className="flex flex-col gap-1.5">
          <FieldLabel>{t("login.password")}</FieldLabel>
          <Input
            name="password"
            type="password"
            autoComplete="current-password"
            required
            placeholder="••••••••••••"
            className="h-10"
          />
        </label>

        <AuthFootLink href={`/${locale}/forgot-password`}>{t("auth.forgotLink")}</AuthFootLink>

        {/* Continues to whichever step the server says is next, never
            straight to the console on this screen's say-so. */}
        <Button type="submit" variant="primary" size="lg" className="w-full justify-center">
          {t("login.continue")}
        </Button>
      </form>

      {/* `login.mfaRequired` — "operator accounts always sign in with a
          second factor" — stood here and is currently false: MFA_ENABLED is
          off for this phase and nobody is asked for a code. A reassurance
          that is wrong is worse on a sign-in screen than no reassurance, so
          it is removed rather than reworded.

          Not made conditional, because this screen has no session and so no
          honest way to ask the server what the policy is; an unauthenticated
          endpoint for it, or a NEXT_PUBLIC_ copy of the flag, would both be
          a second source of truth that can disagree with the first. The
          string is kept in the dictionary: restoring this is one line, on
          the same day MFA_ENABLED goes back to true. */}

      <AuthDivider label={t("auth.orDivider")} />


      {/* Disabled rather than absent: OIDC is implemented, and this
          deployment has not configured an identity provider. The note says
          which of those two things is true. */}
      <Button disabled size="lg" className="w-full justify-center" title={t("auth.ssoNotConfigured")}>
        <IconLock className="size-4" />
        {t("auth.ssoButton")}
      </Button>
    </AuthShell>
  );
}
