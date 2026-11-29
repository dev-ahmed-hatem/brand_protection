import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { resetPasswordAction } from "@/lib/auth";
import { Button, FieldLabel, Input, Note } from "@/components/ui/primitives";
import { AuthFootLink, AuthShell } from "@/components/chrome/authShell";
import { IconCheck } from "@/components/chrome/icons";

/* Setting a new password from a single-use reset link.
 *
 * The token comes from the link and travels in a hidden field, so a failed
 * attempt can be shown without the user having to open the mail again.
 *
 * The policy is listed rather than enforced by a strength meter. A meter
 * tells a user their password is "strong" without telling them what the
 * rules are, and the breach-corpus and reuse checks are server-side facts a
 * meter cannot represent at all — so the four conditions are stated and
 * each one says what it actually checks. The server is what enforces them,
 * and its refusal is what this screen reports.
 *
 * The consequence that matters is also stated: setting a password
 * invalidates every other session on every device (NFR-SEC-05). Someone
 * resetting because they think an account is compromised needs to know that
 * is what this does. */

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

export default async function ResetPasswordPage({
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
      title={t("auth.resetTitle")}
      subtitle={t("auth.resetSubtitle")}
      below={<Note tone="warn">{t("auth.signOutEverywhere")}</Note>}
    >
      {error ? <Note tone="bad">{message || t("auth.signInFailed")}</Note> : null}

      <form action={resetPasswordAction} className="flex flex-col gap-4">
        <input type="hidden" name="locale" value={locale} />
        <input type="hidden" name="token" value={token ?? ""} />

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
              <li key={key} className="flex items-start gap-2 text-body leading-snug text-ink-2">
                {/* Neutral, not green: nothing has been typed, so a tick in a
                    success colour would be claiming the rule is already met. */}
                <IconCheck className="mt-0.5 size-3.5 shrink-0 text-muted" />
                <span className="min-w-0">{t(`auth.${key}`)}</span>
              </li>
            ))}
          </ul>
        </div>

        <Button type="submit" variant="primary" size="lg" className="w-full justify-center">
          {t("auth.setPassword")}
        </Button>
      </form>

      <AuthFootLink href={`/${locale}/login`}>{t("auth.backToSignIn")}</AuthFootLink>
    </AuthShell>
  );
}
