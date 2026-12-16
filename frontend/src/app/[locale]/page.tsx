import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { maybePrincipal } from "@/lib/data";
import { OPERATOR } from "@/lib/brand";
import { Button, Card, CardBody, LinkButton } from "@/components/ui/primitives";
import { AuthLockup } from "@/components/chrome/authShell";

/* The locale root: a landing page when signed out, a redirect when signed in.
 *
 * This used to redirect everybody to `/console`, with a comment saying the
 * console is the primary product. It was wrong in both states. A signed-in
 * client was sent to the console and bounced straight back out by its layout,
 * which checks their scope — two redirects to say "not for you". And a
 * signed-out visitor was sent to a guarded page to be bounced to sign-in,
 * which is two redirects to say one thing.
 *
 * Now the scope decides, the same way `_landing` decides it after a sign-in:
 * an operator belongs in the console, a tenant user in the portal, and nobody
 * in particular belongs here. Keeping the rule in the same shape as the
 * server's is deliberate — two copies that disagree is how a client ends up
 * on a page of refusals.
 */

export const instant = false;

export default async function LocaleIndex({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();

  const principal = await maybePrincipal();
  if (principal) {
    redirect(`/${locale}/${principal.user.scope === "tenant" ? "portal" : "console"}`);
  }

  const t = makeT(locale);
  const ar = locale === "ar";

  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-[72rem] flex-col gap-10 px-5 py-10 sm:px-8 sm:py-14">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <AuthLockup locale={locale} />

        <nav className="flex items-center gap-2">
          <LinkButton href={`/${locale}/login`} size="sm">
            {t("landing.signIn")}
          </LinkButton>
          <LinkButton href={`/${locale}/register`} size="sm" variant="primary">
            {t("landing.register")}
          </LinkButton>
        </nav>
      </header>

      <section className="flex max-w-[52ch] flex-col gap-4">
        <h1 className="display text-display leading-tight text-ink">
          {t("landing.headline")}
        </h1>
        <p className="text-lead leading-relaxed text-ink-2">{t("landing.lead")}</p>
        <div className="mt-2 flex flex-wrap gap-2.5">
          <Link href={`/${locale}/register`}>
            <Button variant="primary" size="lg">
              {t("landing.cta")}
            </Button>
          </Link>
        </div>
        <p className="text-meta leading-snug text-ink-3">{t("landing.ctaNote")}</p>
      </section>

      {/* What the platform does, in the order it does it. Written as the
          sequence rather than as features, because the sequence is what a
          client is buying: finding something is only useful if it ends in
          the thing being gone. */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        {(["detect", "evidence", "remove"] as const).map((step, index) => (
          <Card key={step}>
            <CardBody className="flex flex-col gap-2 px-5 py-4">
              <span className="num text-meta text-ink-3">{`0${index + 1}`}</span>
              <h2 className="text-ui font-medium text-ink">
                {t(`landing.${step}Title`)}
              </h2>
              <p className="text-body leading-relaxed text-ink-2">
                {t(`landing.${step}Body`)}
              </p>
            </CardBody>
          </Card>
        ))}
      </section>

      <footer className="mt-auto flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-border pt-5 text-meta text-ink-3">
        <span>{ar ? OPERATOR.legalAr : OPERATOR.legal}</span>
        <span aria-hidden className="text-border-strong">
          ·
        </span>
        <Link href={`/${locale}/login`} className="hover:text-ink hover:underline">
          {t("landing.signIn")}
        </Link>
      </footer>
    </main>
  );
}
