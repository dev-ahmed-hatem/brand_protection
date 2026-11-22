import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { OPERATOR } from "@/lib/mock/tenants";
import { LinkButton, Button, FieldLabel, Input, Note } from "@/components/ui/primitives";
import { AuthDivider, AuthFootLink, AuthShell } from "@/components/chrome/authShell";
import { IconLock } from "@/components/chrome/icons";

/* Sign-in.
 *
 * Present mainly so the demo can open on something other than a dashboard,
 * and so two requirements are visible as requirements rather than promises:
 * multi-factor is mandatory for every operator account (NFR-SEC-04), and
 * single sign-on is a shipped capability that this deployment has simply
 * not configured yet — which is a different statement from "not supported",
 * and the screen makes that distinction instead of hiding the button.
 *
 * The password field continues to the MFA challenge rather than to the
 * console, because a sign-in that skips the second factor would teach the
 * client exactly the wrong thing about this product. */

export default async function LoginPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);
  const mailDomain = OPERATOR.reportsMailbox.split("@")[1];

  return (
    <AuthShell locale={locale} t={t} title={t("login.signIn")} subtitle={t("app.tagline")}>
      <label className="flex flex-col gap-1.5">
        <FieldLabel>{t("login.email")}</FieldLabel>
        <Input placeholder={`name@${mailDomain}`} />
      </label>

      <label className="flex flex-col gap-1.5">
        <FieldLabel>{t("login.password")}</FieldLabel>
        <Input placeholder="••••••••••••" />
      </label>

      <AuthFootLink href={`/${locale}/forgot-password`}>{t("auth.forgotLink")}</AuthFootLink>

      {/* Continues to the second factor, never straight to the console. */}
      <LinkButton
        href={`/${locale}/login/mfa`}
        variant="primary"
        size="lg"
        className="w-full justify-center"
      >
        {t("login.continue")}
      </LinkButton>

      <Note tone="accent">{t("login.mfaRequired")}</Note>

      <AuthDivider label={t("auth.orDivider")} />

      {/* Disabled rather than absent: OIDC is implemented, and this
          deployment has not configured an identity provider. The note says
          which of those two things is true. */}
      <Button disabled size="lg" className="w-full justify-center" title={t("auth.ssoNotConfigured")}>
        <IconLock className="size-4" />
        {t("auth.ssoButton")}
      </Button>
      <p className="text-body leading-relaxed text-ink-3">{t("auth.ssoNotConfigured")}</p>

      <div className="flex flex-col gap-3 border-t border-border-subtle pt-4">
        <Note tone="warn">{t("login.demoNotice")}</Note>
        <div className="flex flex-wrap items-center justify-center gap-x-4 gap-y-1.5 text-body">
          <Link href={`/${locale}/console`} className="text-accent-text hover:underline">
            {t("app.operator")}
          </Link>
          <span aria-hidden className="text-border-strong">
            ·
          </span>
          <Link href={`/${locale}/portal`} className="text-accent-text hover:underline">
            {t("app.portal")}
          </Link>
          <span aria-hidden className="text-border-strong">
            ·
          </span>
          <Link href={`/${locale}/login/mfa/enroll`} className="text-accent-text hover:underline">
            {t("auth.enrollTitle")}
          </Link>
        </div>
      </div>
    </AuthShell>
  );
}
