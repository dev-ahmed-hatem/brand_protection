import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, listPackages } from "@/lib/data";
import {
  Card,
  CardBody,
  CardHead,
  Chevron,
  FieldLabel,
  Input,
  Note,
  SectionHead,
  Select,
} from "@/components/ui/primitives";
import { IconLock } from "@/components/chrome/icons";
import { Context } from "@/components/domain/formShell";
import { OnboardSubmit, PackageChoice } from "@/components/domain/adminForms";
import { createTenantAction } from "@/lib/tenantActions";
import { errorMessage } from "@/lib/formResult";

/* Tenant onboarding (FR-ADM-01, FR-TEN-01, AC-M1-01).
 *
 * The claim being demonstrated is that an operator_admin takes a client on
 * end to end with no developer involvement. This screen is the first half
 * of that: everything `POST /tenants` can be told before the client exists.
 *
 * The second half genuinely cannot happen here, and the screen now says so
 * rather than implying otherwise. Monitored assets, brand authorisation,
 * quota overrides, portal users and distribution lists all address a tenant
 * by id — there is no id until this form is submitted — so they belong on
 * the client's own screen, and section 2 below links to each of them with
 * the ones that block activation marked.
 *
 * It used to be nine numbered sections with every FR-TEN-01 item drawn as a
 * control, which made a truer-looking claim than the product could keep: a
 * form that collects an escalation contact and a brand-authorisation
 * document and then posts neither is a form that has lost them. Fewer
 * fields that save, plus an honest list of what is still outstanding, is
 * the better demonstration of the same requirement.
 *
 * The timeout policy keeps its lock and its warning. It holds indefinitely
 * by default, and changing it is the one setting that decides whether the
 * platform may act against a live site with nobody watching (FR-ESC-07).
 */

/** What still has to be done on the client's own screen before it can be
 *  activated, and what merely should be. `blocking` is not decoration: a
 *  tenant with no brand authorisation has takedown submission refused. */
const NEXT_STEPS = [
  { key: "authorisation", blocking: true },
  { key: "assets", blocking: true },
  { key: "users", blocking: false },
  { key: "quotas", blocking: false },
  { key: "delivery", blocking: false },
] as const;

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function OnboardTenantPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  /* A refusal from the last attempt, in the backend's own words — a short
     name already taken is the one that happens. */
  searchParams: Promise<{ error?: string; m?: string; mAr?: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  /* The endpoint behind this screen calls `require('tenant.manage')` and
     refuses regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. */
  if (!(await can("tenant.manage"))) {
    return <NotPermitted capability="tenant.manage" locale={locale} t={t} />;
  }

  const ar = locale === "ar";
  const query = await searchParams;
  const failed = errorMessage(locale, query, t("actions.failed"));
  const back = `/${locale}/console/admin/new`;
  const packages = await listPackages();

  return (
    <div className="flex flex-col gap-5">
      <nav className="flex items-center gap-1.5 text-body text-ink-3">
        <Link href={`/${locale}/console/admin`} className="hover:text-ink hover:underline">
          {t("admin.tenantsTitle")}
        </Link>
        <Chevron size={11} />
        <span className="text-ink-2">{t("onboarding.title")}</span>
      </nav>

      <SectionHead title={t("onboarding.title")} caption={t("onboarding.subtitle")} />

      {failed ? <Note tone="bad">{failed}</Note> : null}

      <form action={createTenantAction} className="flex flex-col gap-5">
        <Context locale={locale} back={back} />

        {/* ── Identity ──────────────────────────────────────────────── */}
        <Card>
          <CardHead
            title={t("onboarding.steps.identity")}
            caption={t("onboarding.identityHint")}
            dense
          />
          <CardBody className="flex flex-col gap-4 px-5 py-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <label className="flex flex-col gap-1.5">
                <FieldLabel>{t("onboarding.tenantName")}</FieldLabel>
                <Input
                  name="name"
                  required
                  maxLength={160}
                  placeholder={ar ? "مثال: بنك المثال" : "e.g. Example Bank"}
                />
              </label>
              <label className="flex flex-col gap-1.5">
                {/* Both names, not just the Latin one: the portal, the
                    reports and the takedown correspondence each render in
                    whichever language their reader reads. */}
                <FieldLabel>{t("onboarding.tenantNameAr")}</FieldLabel>
                <Input name="nameAr" required maxLength={160} placeholder="بنك المثال" />
              </label>
              <label className="flex flex-col gap-1.5">
                <FieldLabel>{t("onboarding.sector")}</FieldLabel>
                <Input
                  name="sector"
                  required
                  maxLength={120}
                  placeholder={ar ? "الخدمات المصرفية" : "Retail banking"}
                />
              </label>
              <label className="flex flex-col gap-1.5">
                <FieldLabel>{t("admin.sectorAr")}</FieldLabel>
                <Input name="sectorAr" maxLength={120} placeholder="الخدمات المصرفية" />
              </label>
              <label className="flex flex-col gap-1.5">
                <FieldLabel hint={t("onboarding.shortNameHint")}>
                  {t("onboarding.shortName")}
                </FieldLabel>
                <Input
                  name="shortName"
                  required
                  maxLength={40}
                  mono
                  placeholder="exbank"
                  autoComplete="off"
                />
              </label>
              <div className="grid grid-cols-2 gap-4">
                <label className="flex flex-col gap-1.5">
                  <FieldLabel hint={t("onboarding.markHint")}>{t("onboarding.mark")}</FieldLabel>
                  <Input name="mark" maxLength={2} mono placeholder="EB" autoComplete="off" />
                </label>
                <label className="flex flex-col gap-1.5">
                  <FieldLabel>{t("onboarding.brandColours")}</FieldLabel>
                  <Input name="accent" mono value="#3f6cb4" maxLength={7} />
                </label>
              </div>
            </div>

            <PackageChoice packages={packages} locale={locale} t={t} />
            <Note tone="neutral">{t("onboarding.lifecycleNote")}</Note>
          </CardBody>
        </Card>

        {/* ── How it runs ───────────────────────────────────────────── */}
        <Card>
          <CardHead
            title={t("onboarding.steps.cadence")}
            caption={t("admin.cadenceSubtitle")}
            dense
          />
          <CardBody className="grid grid-cols-1 gap-4 px-5 py-4 sm:grid-cols-3">
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("admin.cadence")}</FieldLabel>
              <Select
                name="defaultCadence"
                value="every_6h"
                options={(["hourly", "every_6h", "every_12h", "daily", "weekly"] as const).map(
                  (c) => ({ value: c, label: t(`admin.${c}`) }),
                )}
              />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel hint={t("admin.tenantLocaleHint")}>
                {t("admin.tenantLocale")}
              </FieldLabel>
              <Select
                name="tenantLocale"
                value="ar"
                options={[
                  { value: "en", label: "English" },
                  { value: "ar", label: "العربية" },
                ]}
              />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel hint={t("admin.tenantTimezoneHint")}>
                {t("profile.timezone")}
              </FieldLabel>
              <Select
                name="timezone"
                value="Asia/Riyadh"
                options={[
                  { value: "Asia/Riyadh", label: "Asia/Riyadh (UTC+3)" },
                  { value: "Asia/Dubai", label: "Asia/Dubai (UTC+4)" },
                  { value: "UTC", label: "UTC" },
                ]}
              />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel hint={t("admin.retentionTenantHint")}>
                {t("settings.retentionPeriod")}
              </FieldLabel>
              <Input name="retentionYears" value="7" inputMode="numeric" mono />
            </label>
          </CardBody>
        </Card>

        {/* ── Escalation policy ─────────────────────────────────────── */}
        <Card>
          <CardHead
            title={t("onboarding.steps.escalation")}
            caption={t("admin.escalationHint")}
            dense
          />
          <CardBody className="flex flex-col gap-4 px-5 py-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <label className="flex flex-col gap-1.5">
                <FieldLabel hint={t("admin.holdTimerHint")}>{t("admin.holdTimer")}</FieldLabel>
                <Select
                  name="holdMinutes"
                  value="30"
                  options={[15, 30, 45, 60].map((m) => ({
                    value: String(m),
                    label: `${m} min`,
                  }))}
                />
              </label>
              <label className="flex flex-col gap-1.5">
                <FieldLabel>
                  <span className="flex items-center gap-1.5">
                    <IconLock className="size-3.5 shrink-0 text-med-ink" />
                    {t("admin.timeoutPolicy")}
                  </span>
                </FieldLabel>
                <Select
                  name="timeoutPolicy"
                  value="hold_indefinitely"
                  options={[
                    { value: "hold_indefinitely", label: t("admin.holdIndefinitely") },
                    { value: "auto_proceed", label: t("admin.autoProceed") },
                  ]}
                />
              </label>
            </div>

            <Note tone="warn">{t("admin.timeoutWarning")}</Note>

            <label className="flex items-baseline gap-2">
              <input
                type="checkbox"
                name="fourEyesRequired"
                value="1"
                defaultChecked
                className="accent-accent"
              />
              <span className="flex min-w-0 flex-col">
                <span className="text-ui text-ink">{t("admin.fourEyes")}</span>
                <span className="text-meta leading-snug text-ink-3">
                  {t("users.fourEyesNote")}
                </span>
              </span>
            </label>
          </CardBody>
        </Card>

        <OnboardSubmit t={t} />
      </form>

      {/* ── What happens on the client's own screen ───────────────────
          Outside the form, because none of it can be sent with the form:
          each one addresses a tenant that does not exist yet. */}
      <Card>
        <CardHead
          title={t("onboarding.steps.review")}
          caption={t("onboarding.nextStepsHint")}
          dense
        />
        <CardBody className="flex flex-col gap-3 px-5 py-4">
          <ul className="flex flex-col gap-2.5">
            {NEXT_STEPS.map((step) => (
              <li key={step.key} className="flex items-start gap-2.5">
                <span
                  aria-hidden
                  className={
                    step.blocking
                      ? "mt-1.5 size-1.5 shrink-0 rounded-full bg-crit"
                      : "mt-1.5 size-1.5 shrink-0 rounded-full bg-border-strong"
                  }
                />
                <span className="flex min-w-0 flex-col">
                  <span className="text-ui text-ink">
                    {t(`onboarding.next.${step.key}`)}
                  </span>
                  <span className="text-meta leading-snug text-ink-3">
                    {t(`onboarding.nextWhy.${step.key}`)}
                  </span>
                </span>
              </li>
            ))}
          </ul>
          <Note tone="accent">{t("onboarding.activateHint")}</Note>
        </CardBody>
      </Card>
    </div>
  );
}
