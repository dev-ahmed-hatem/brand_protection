import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { registerAction } from "@/lib/auth";
import { Button, FieldLabel, Input, Note } from "@/components/ui/primitives";
import { AuthFootLink, AuthShell } from "@/components/chrome/authShell";
import { IconCheck } from "@/components/chrome/icons";

/* Self-service sign-up (FR-TEN-07).
 *
 * One form, not two. Asking for the organisation and the domain after
 * verification would be a second form on the far side of an email round trip,
 * which is where sign-ups are abandoned — so everything the flow needs is
 * collected here and nothing is asked twice.
 *
 * Two things this screen is careful not to say.
 *
 *   · Whether the address is already registered. The endpoint answers
 *     identically either way and so does this screen, because a sign-up form
 *     that replies "that address is taken" enumerates the client list. The
 *     consequence is honest and slightly awkward: somebody who already has an
 *     account is told to check their email and receives nothing. The note
 *     under the form says so, which is the best available answer.
 *   · What happens to the domain. Monitoring a domain is a statement about
 *     what we watch, not about who owns it — and filing a takedown is a
 *     different question, answered by the brand authorisation the portal asks
 *     for afterwards (FR-TEN-06). Saying that here stops the sign-up reading
 *     as a claim of ownership.
 *
 * The typed values come back in the query string on a refusal, so a short
 * password does not cost somebody their company name. The password itself is
 * never carried: a credential in a query string is a credential in a browser
 * history.
 */

export const instant = false;

/* Exactly what `AUTH_PASSWORD_VALIDATORS` enforces, in the order the
   validators run. Same list as the invitation and reset screens, for the same
   reason: a policy list is a promise about what will be refused. */
const POLICY = [
  "policyLength",
  "policyNotCommon",
  "policyNotNumeric",
  "policyNotPersonal",
] as const;

export default async function RegisterPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{
    error?: string;
    m?: string;
    mAr?: string;
    email?: string;
    name?: string;
    organisation?: string;
    organisationAr?: string;
    sector?: string;
    primaryDomain?: string;
  }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();

  const query = await searchParams;
  const t = makeT(locale);
  const message = locale === "ar" ? query.mAr || query.m : query.m;

  return (
    <AuthShell
      locale={locale}
      t={t}
      title={t("register.title")}
      subtitle={t("register.subtitle")}
      below={<Note tone="neutral">{t("register.privacyNote")}</Note>}
    >
      {query.error ? <Note tone="bad">{message || t("register.failed")}</Note> : null}

      <form action={registerAction} className="flex flex-col gap-4">
        <input type="hidden" name="locale" value={locale} />

        <div className="flex flex-col gap-1.5">
          <FieldLabel htmlFor="f-organisation">{t("register.organisation")}</FieldLabel>
          <Input
            name="organisation"
            value={query.organisation}
            required
            autoComplete="organization"
            placeholder={t("register.organisationHint")}
            className="h-10"
          />
        </div>

        <div className="flex flex-col gap-1.5">
          <FieldLabel htmlFor="f-primaryDomain">{t("register.primaryDomain")}</FieldLabel>
          <Input
            name="primaryDomain"
            value={query.primaryDomain}
            mono
            autoComplete="url"
            placeholder="example.com"
            className="h-10"
          />
          <p className="text-meta leading-snug text-ink-3">
            {t("register.primaryDomainHint")}
          </p>
        </div>

        <div className="flex flex-col gap-1.5">
          <FieldLabel htmlFor="f-sector">{t("register.sector")}</FieldLabel>
          <Input
            name="sector"
            value={query.sector}
            placeholder={t("register.sectorHint")}
            className="h-10"
          />
        </div>

        <div className="border-t border-border-subtle pt-4" />

        <div className="flex flex-col gap-1.5">
          <FieldLabel htmlFor="f-name">{t("register.name")}</FieldLabel>
          <Input
            name="name"
            value={query.name}
            required
            autoComplete="name"
            className="h-10"
          />
        </div>

        <div className="flex flex-col gap-1.5">
          <FieldLabel htmlFor="f-email">{t("register.email")}</FieldLabel>
          <Input
            name="email"
            type="email"
            value={query.email}
            required
            mono
            autoComplete="email"
            className="h-10"
          />
        </div>

        <div className="flex flex-col gap-1.5">
          <FieldLabel htmlFor="f-password">{t("auth.newPassword")}</FieldLabel>
          <Input
            name="password"
            type="password"
            autoComplete="new-password"
            required
            placeholder="••••••••••••••"
            className="h-10"
          />
        </div>

        <div className="flex flex-col gap-1.5">
          <FieldLabel htmlFor="f-confirm">{t("auth.confirmPassword")}</FieldLabel>
          <Input
            name="confirm"
            type="password"
            autoComplete="new-password"
            required
            placeholder="••••••••••••••"
            className="h-10"
          />
        </div>

        <div className="flex flex-col gap-2 rounded-sm border border-border bg-sunken px-3 py-2.5">
          <p className="label">{t("auth.policyTitle")}</p>
          <ul className="flex flex-col gap-1.5">
            {POLICY.map((key) => (
              <li
                key={key}
                className="flex items-start gap-2 text-body leading-snug text-ink-2"
              >
                {/* Neutral, not green: nothing has been typed, so a tick in a
                    success colour would claim the rule is already met. */}
                <IconCheck className="mt-0.5 size-3.5 shrink-0 text-muted" />
                <span className="min-w-0">{t(`auth.${key}`)}</span>
              </li>
            ))}
          </ul>
        </div>

        {/* No language selector. The page's own locale is the choice — a
            visitor reading this in Arabic is on /ar — and the action sends it,
            so a second control would either duplicate the decision or be inert.
            The account's language is changeable afterwards on the profile
            screen, which is where every other preference lives. */}

        <Button type="submit" variant="primary" size="lg" className="w-full justify-center">
          {t("register.cta")}
        </Button>
      </form>

      <AuthFootLink href={`/${locale}/login`}>{t("register.haveAccount")}</AuthFootLink>
    </AuthShell>
  );
}
