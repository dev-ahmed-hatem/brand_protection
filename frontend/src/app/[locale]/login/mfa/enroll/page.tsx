import { notFound, redirect } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { pendingUser } from "@/lib/data";
import { beginEnrolment, confirmEnrolmentAction } from "@/lib/auth";
import {
  Button,
  FieldLabel,
  Input,
  Note,
} from "@/components/ui/primitives";
import { AuthFootLink, AuthShell, AuthStep } from "@/components/chrome/authShell";
import { IconKey } from "@/components/chrome/icons";

/* MFA enrolment (NFR-SEC-04, AC-M0-05).
 *
 * Enforcement is at first sign-in: an invited operator reaches this screen
 * and cannot reach the console from it except by finishing. That is why
 * there is no "skip for now" — a mandatory control with a skip link is a
 * recommendation.
 *
 * The secret is real, minted by the server for the account part-way through
 * signing in. Rendering the page begins enrolment, which the backend treats
 * as resumable: reloading shows the same secret rather than invalidating the
 * code the user has just typed in, and leaves no trail of half-enrolled
 * devices.
 *
 * There is no QR code. Encoding one needs either a dependency this project
 * does not carry or a hand-written encoder whose correctness nobody here can
 * verify, and a QR that does not scan is worse than none. The two paths that
 * do work are offered instead: the `otpauth://` link, which opens the
 * authenticator directly on the device holding it, and the setup key, which
 * every authenticator accepts by hand.
 *
 * Recovery codes are shown once, on the next screen, because they exist only
 * in that one response — the server keeps keyed hashes. */

export const instant = false;

/** Grouped in fours. A 32-character base32 secret typed by hand from an
 *  unbroken run is where transcription errors come from. */
function grouped(secret: string): string {
  return (secret.match(/.{1,4}/g) ?? []).join(" ");
}

export default async function MfaEnrollPage({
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

  const enrolment = await beginEnrolment();
  const message = locale === "ar" ? mAr || m : m;

  if (!enrolment) {
    return (
      <AuthShell
        locale={locale}
        t={t}
        title={t("auth.enrollTitle")}
        subtitle={t("auth.enrolStartFailed")}
      >
        <AuthFootLink href={`/${locale}/login`}>{t("auth.backToSignIn")}</AuthFootLink>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      locale={locale}
      t={t}
      width="wide"
      title={t("auth.enrollTitle")}
      subtitle={t("auth.enrollSubtitle")}
    >
      {error ? <Note tone="bad">{message || t("auth.signInFailed")}</Note> : null}

      <AuthStep n={1} title={t("auth.enrollStepApp")} hint={t("auth.enrollStepAppHint")}>
        <div className="flex min-w-0 flex-col gap-2.5">
          <FieldLabel>{t("auth.enrollSecret")}</FieldLabel>
          <code
            className="ident block break-all rounded-xs border border-border bg-sunken px-2.5 py-2 text-ui leading-relaxed text-ink"
            /* The key is an identifier, not prose: it stays LTR even on the
               Arabic side, where a bidi reorder would make it unreadable. */
            dir="ltr"
          >
            {grouped(enrolment.secret)}
          </code>

          {/* On the device holding the screen, this hands the account
              straight to the authenticator. On a desktop the key above is
              the path, which is why both are here. */}
          <a
            href={enrolment.uri}
            className="self-start text-ui font-medium text-accent-text hover:underline"
            dir="ltr"
          >
            {t("auth.enrollStepApp")} →
          </a>
        </div>
      </AuthStep>

      <form action={confirmEnrolmentAction} className="flex flex-col gap-5">
        <input type="hidden" name="locale" value={locale} />
        <input type="hidden" name="deviceId" value={enrolment.deviceId} />

        <AuthStep n={2} title={t("auth.enrollStepVerify")}>
          <label className="flex max-w-[260px] flex-col gap-1.5">
            <FieldLabel>{t("auth.mfaCode")}</FieldLabel>
            <Input
              name="code"
              autoComplete="one-time-code"
              inputMode="numeric"
              required
              maxLength={9}
              placeholder="000 000"
              mono
              className="h-10 text-center text-subhead tracking-[0.3em]"
            />
          </label>
        </AuthStep>

        <AuthStep n={3} title={t("auth.enrollStepCodes")} hint={t("auth.enrollCodesHint")}>
          <Button type="submit" variant="primary" size="lg" className="w-full justify-center">
            {t("auth.finishEnrolment")}
          </Button>
        </AuthStep>
      </form>

      <div className="flex flex-col gap-3 border-t border-border-subtle pt-4">
        <Note tone="accent">
          <span className="font-medium">{t("auth.preferKey")}</span> — {t("auth.preferKeyHint")}
        </Note>
        {/* Disabled rather than absent: a security key is the better factor
            and this deployment does not implement WebAuthn. */}
        <Button disabled size="md" className="self-start" title={t("auth.ssoNotConfigured")}>
          <IconKey className="size-4" />
          {t("auth.preferKey")}
        </Button>
      </div>
    </AuthShell>
  );
}
