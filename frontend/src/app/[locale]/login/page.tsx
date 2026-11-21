import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { OPERATOR } from "@/lib/mock/tenants";
import {
  LinkButton,
  Card,
  CardBody,
  FieldLabel,
  Input,
  Note,
} from "@/components/ui/primitives";
import { Wordmark } from "@/components/chrome/shell";
import { LocaleToggle } from "@/components/chrome/interactive";

/* Sign-in. Present mainly so the demo can open on something other than a
 * dashboard, and so MFA is visible as a requirement rather than a promise —
 * multi-factor is enforced for all operator accounts (AC-M0-05). */

export default async function LoginPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  return (
    <div className="flex min-h-screen flex-col">
      <header className="flex items-center justify-between gap-4 px-5 py-4 sm:px-8">
        <Wordmark locale={locale} />
        <LocaleToggle locale={locale} label={t("common.language")} />
      </header>

      <main className="flex flex-1 items-center justify-center px-4 py-10">
        <div className="w-full max-w-[400px]">
          <div className="mb-6 text-center">
            <h1 className="display text-display leading-tight">{t("login.signIn")}</h1>
            <p className="mt-1.5 text-ui text-ink-3">{t("app.tagline")}</p>
          </div>

          <Card>
            <CardBody className="flex flex-col gap-4 px-5 py-5">
              <label className="flex flex-col gap-1.5">
                <FieldLabel>{t("login.email")}</FieldLabel>
                <Input placeholder={`name@${OPERATOR.reportsMailbox.split("@")[1]}`} />
              </label>

              <label className="flex flex-col gap-1.5">
                <FieldLabel>{t("login.password")}</FieldLabel>
                <Input placeholder="••••••••••••" />
              </label>

              <label className="flex flex-col gap-1.5">
                <FieldLabel hint={t("login.mfaHint")}>{t("login.mfa")}</FieldLabel>
                <Input placeholder="000 000" mono className="tracking-[0.3em]" />
              </label>

              <LinkButton
                href={`/${locale}/console`}
                variant="primary"
                className="mt-1 w-full justify-center"
              >
                {t("login.continue")}
              </LinkButton>

              <Note tone="accent">{t("login.mfaRequired")}</Note>
            </CardBody>
          </Card>

          <div className="mt-4 flex flex-col gap-3">
            <Note tone="warn">{t("login.demoNotice")}</Note>
            <div className="flex justify-center gap-4 text-body">
              <Link href={`/${locale}/console`} className="text-accent hover:underline">
                {t("app.operator")}
              </Link>
              <span aria-hidden className="text-border-strong">
                ·
              </span>
              <Link href={`/${locale}/portal`} className="text-accent hover:underline">
                {t("app.portal")}
              </Link>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
