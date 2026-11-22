import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { currentUser } from "@/lib/data";
import {
  Button,
  FieldLabel,
  Input,
  LinkButton,
  Note,
  Toggle,
} from "@/components/ui/primitives";
import { AuthDivider, AuthFootLink, AuthShell } from "@/components/chrome/authShell";
import { IconKey } from "@/components/chrome/icons";

/* The second factor (NFR-SEC-04).
 *
 * Two things on this screen are deliberate rather than decorative:
 *
 *   · The security-key path is offered first-class, not as a fallback. A
 *     hardware key resists phishing in a way a six-digit code cannot, which
 *     matters more than usual for a product whose users spend their day
 *     looking at credential-harvesting pages.
 *   · The lockout and audit behaviour is stated. Five failed codes lock the
 *     account for fifteen minutes and every attempt is recorded with its
 *     source address — saying so is cheap, and a client's GRC function will
 *     ask.
 *
 * "Remember this device" is a per-browser trust, so it is phrased that way
 * rather than as "remember me", which reads as a session length. */

export default async function MfaPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);
  const user = currentUser();

  return (
    <AuthShell
      locale={locale}
      t={t}
      title={t("auth.mfaTitle")}
      subtitle={t("auth.mfaSubtitle")}
    >
      {/* Who is signing in. Without it, a user with two accounts cannot tell
          which one the code is for. */}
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

      <label className="flex flex-col gap-1.5">
        <FieldLabel hint={t("login.mfaHint")}>{t("auth.mfaCode")}</FieldLabel>
        <Input placeholder="000 000" mono className="h-11 text-center text-head tracking-[0.3em]" />
      </label>

      <label className="flex items-start gap-2.5 rounded-sm border border-border bg-surface px-3 py-2.5">
        <Toggle on={false} label={t("auth.trustDevice")} />
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="text-ui text-ink">{t("auth.trustDevice")}</span>
          <span className="text-body leading-snug text-ink-3">{t("auth.trustDeviceHint")}</span>
        </span>
      </label>

      <LinkButton
        href={`/${locale}/console`}
        variant="primary"
        size="lg"
        className="w-full justify-center"
      >
        {t("auth.verify")}
      </LinkButton>

      <AuthDivider label={t("auth.orDivider")} />

      <Button size="lg" className="w-full justify-center">
        <IconKey className="size-4" />
        {t("auth.useSecurityKey")}
      </Button>

      <AuthFootLink href={`/${locale}/login`}>{t("auth.useRecoveryCode")}</AuthFootLink>

      <Note tone="neutral">{t("auth.mfaFailNote")}</Note>
    </AuthShell>
  );
}
