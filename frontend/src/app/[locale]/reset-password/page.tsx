import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { FieldLabel, Input, LinkButton, Note } from "@/components/ui/primitives";
import { AuthFootLink, AuthShell } from "@/components/chrome/authShell";
import { IconCheck } from "@/components/chrome/icons";

/* Setting a new password from a single-use reset link.
 *
 * The policy is listed rather than enforced by a strength meter. A meter
 * tells a user their password is "strong" without telling them what the
 * rules are, and the breach-corpus and reuse checks are server-side facts a
 * meter cannot represent at all — so the four conditions are stated and
 * each one says what it actually checks.
 *
 * The consequence that matters is also stated: setting a password
 * invalidates every other session on every device (NFR-SEC-05). Someone
 * resetting because they think an account is compromised needs to know that
 * is what this does. */

const POLICY = ["policyLength", "policyClasses", "policyBreach", "policyReuse"] as const;

export default async function ResetPasswordPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  return (
    <AuthShell
      locale={locale}
      t={t}
      title={t("auth.resetTitle")}
      subtitle={t("auth.resetSubtitle")}
      below={<Note tone="warn">{t("auth.signOutEverywhere")}</Note>}
    >
      <label className="flex flex-col gap-1.5">
        <FieldLabel>{t("auth.newPassword")}</FieldLabel>
        <Input placeholder="••••••••••••••" />
      </label>

      <label className="flex flex-col gap-1.5">
        <FieldLabel>{t("auth.confirmPassword")}</FieldLabel>
        <Input placeholder="••••••••••••••" />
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

      <LinkButton
        href={`/${locale}/login/mfa`}
        variant="primary"
        size="lg"
        className="w-full justify-center"
      >
        {t("auth.setPassword")}
      </LinkButton>

      <AuthFootLink href={`/${locale}/login`}>{t("auth.backToSignIn")}</AuthFootLink>
    </AuthShell>
  );
}
