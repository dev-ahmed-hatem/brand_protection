import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { acceptInvitationAction } from "@/lib/auth";
import { Button, FieldLabel, Input, Note } from "@/components/ui/primitives";
import { AuthFootLink, AuthShell } from "@/components/chrome/authShell";
import { IconCheck } from "@/components/chrome/icons";

/* Setting up an account from an invitation link.
 *
 * Almost the reset-password screen, and deliberately so: both are a token
 * from a link, a password chosen twice, and a server that decides what
 * happens next. The differences are the two things an invited person does
 * not know and a resetting person does.
 *
 *   · What they have been granted is not theirs to choose. The role, the
 *     scope and the client were fixed by whoever invited them, and
 *     accepting cannot change any of it — stated here so nobody goes
 *     looking for the control.
 *   · An operator account will be asked to enrol a second factor straight
 *     afterwards (NFR-SEC-04). That is the server's routing decision and
 *     this screen does not predict it, but the policy list says the
 *     password is not the whole of it.
 *
 * The token travels in a hidden field so a refused attempt can be shown
 * without the person having to find the original message again.
 */

export const instant = false;

/* Exactly what `AUTH_PASSWORD_VALIDATORS` enforces, in the order the
   validators run. It used to claim fourteen characters, a breach corpus
   and a five-password history: the first was stricter than the rule, and
   the other two were checks nothing performed. A policy list is a promise
   about what will be refused, so it has to match what refuses. */
const POLICY = [
  "policyLength",
  "policyNotCommon",
  "policyNotNumeric",
  "policyNotPersonal",
] as const;

export default async function AcceptInvitePage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{ token?: string; error?: string; m?: string; mAr?: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const { token, error, m, mAr } = await searchParams;
  const t = makeT(locale);
  const message = locale === "ar" ? mAr || m : m;

  return (
    <AuthShell
      locale={locale}
      t={t}
      title={t("auth.acceptTitle")}
      subtitle={t("auth.acceptSubtitle")}
      below={<Note tone="neutral">{t("auth.acceptExpired")}</Note>}
    >
      {error ? <Note tone="bad">{message || t("auth.signInFailed")}</Note> : null}

      {/* No token at all means the link was truncated or typed by hand.
          Say that rather than showing a form that cannot succeed. */}
      {!token ? (
        <Note tone="warn">{t("auth.acceptNoToken")}</Note>
      ) : (
        <form action={acceptInvitationAction} className="flex flex-col gap-4">
          <input type="hidden" name="locale" value={locale} />
          <input type="hidden" name="token" value={token} />

          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("auth.newPassword")}</FieldLabel>
            <Input
              name="password"
              type="password"
              autoComplete="new-password"
              required
              placeholder="••••••••••••••"
              className="h-10"
            />
          </label>

          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("auth.confirmPassword")}</FieldLabel>
            <Input
              name="confirm"
              type="password"
              autoComplete="new-password"
              required
              placeholder="••••••••••••••"
              className="h-10"
            />
          </label>

          <div className="flex flex-col gap-2 rounded-sm border border-border bg-sunken px-3 py-2.5">
            <p className="label">{t("auth.policyTitle")}</p>
            <ul className="flex flex-col gap-1.5">
              {POLICY.map((key) => (
                <li
                  key={key}
                  className="flex items-start gap-2 text-body leading-snug text-ink-2"
                >
                  {/* Neutral, not green: nothing has been typed, so a tick in
                      a success colour would claim the rule is already met. */}
                  <IconCheck className="mt-0.5 size-3.5 shrink-0 text-muted" />
                  <span className="min-w-0">{t(`auth.${key}`)}</span>
                </li>
              ))}
            </ul>
          </div>

          <Button type="submit" variant="primary" size="lg" className="w-full justify-center">
            {t("auth.acceptCta")}
          </Button>
        </form>
      )}

      <AuthFootLink href={`/${locale}/login`}>{t("auth.backToSignIn")}</AuthFootLink>
    </AuthShell>
  );
}
