import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { acknowledgeRecoveryCodesAction, recoveryCodesOnce } from "@/lib/auth";
import { AuthFootLink, AuthShell } from "@/components/chrome/authShell";
import { Button, Card, CardBody, Note } from "@/components/ui/primitives";

/* Recovery codes, shown exactly once.
 *
 * They exist in plaintext only in the response that minted them — the server
 * keeps keyed hashes and has no way to show them again. So they arrive here
 * in an httpOnly, SameSite=Strict cookie set by the enrolment action rather
 * than in the URL, which would put them in browser history, in a referrer
 * and in every proxy log between here and there.
 *
 * Acknowledging drops the cookie and continues into the console. A user who
 * navigates away without acknowledging loses them, which is the truth of the
 * situation rather than a design choice — and the screen says so instead of
 * implying they can come back for them. */

export const instant = false;

export default async function RecoveryCodesPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  const codes = await recoveryCodesOnce();

  if (codes.length === 0) {
    return (
      <AuthShell
        locale={locale}
        t={t}
        title={t("auth.recoveryTitle")}
        subtitle={t("auth.recoveryGone")}
      >
        <AuthFootLink href={`/${locale}/console`}>{t("app.operator")}</AuthFootLink>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      locale={locale}
      t={t}
      width="wide"
      title={t("auth.recoveryTitle")}
      subtitle={t("auth.recoverySubtitle")}
    >
      <Card tone="flush">
        <CardBody className="px-3 py-3">
          {/* Codes are identifiers: LTR and monospaced in both locales, so a
              bidi reorder cannot change what the reader copies down. */}
          <ul className="grid grid-cols-2 gap-x-4 gap-y-1.5 sm:grid-cols-4" dir="ltr">
            {codes.map((code) => (
              <li key={code} className="ident text-body text-ink-2">
                {code}
              </li>
            ))}
          </ul>
        </CardBody>
      </Card>

      <Note tone="warn">{t("auth.enrollCodesHint")}</Note>

      <form action={acknowledgeRecoveryCodesAction}>
        <input type="hidden" name="locale" value={locale} />
        <Button type="submit" variant="primary" size="lg" className="w-full justify-center">
          {t("auth.recoverySaved")}
        </Button>
      </form>
    </AuthShell>
  );
}
