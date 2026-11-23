import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, listReportTemplates } from "@/lib/data";
import { fmtNum } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  Chevron,
  cn,
  FieldLabel,
  Input,
  Note,
  SectionHead,
  Select,
  SettingRow,
  Tag,
  Toggle,
} from "@/components/ui/primitives";
import { IconAlert, IconCheck, IconLock, IconPlus } from "@/components/chrome/icons";

/* Tenant onboarding (FR-ADM-01, FR-TEN-01, AC-M1-01).
 *
 * The claim being demonstrated is that an operator_admin configures a tenant
 * end-to-end with no developer involvement. So every item the specification
 * lists in FR-TEN-01 appears here as a control — name, package, contacts,
 * assets, cadence, quotas, report template, CC lists, escalation policy —
 * and nothing is left to "we will set that up for you".
 *
 * Shape note: this is one long form with numbered sections, not a
 * multi-step wizard with next/back. Onboarding is not linear in practice —
 * the brand terms arrive before the authorisation document, and the
 * escalation contact arrives last — and a wizard that will not let you fill
 * step 6 until step 3 is complete turns that into eight sittings. A single
 * form lets the configuration be built up in whatever order the information
 * arrives, with the required-before-activation items marked so nothing is
 * lost.
 *
 * Three fields carry a lock: brand-seed authorisation, the reference login
 * screenshots, and the timeout policy. The first two block takedown
 * submission and visual comparison respectively; the third holds
 * indefinitely by default and changing it is an audited configuration
 * change.
 */

/** The sections, in the order the form presents them. Each one maps to an
 *  `onboarding.steps.*` string so the index and the heading cannot drift. */
const SECTIONS = [
  "identity",
  "contacts",
  "assets",
  "brandAssets",
  "cadence",
  "authorisation",
  "delivery",
  "escalation",
  "review",
] as const;

function Section({
  n,
  title,
  required,
  children,
  requiredLabel,
}: {
  n: number;
  title: string;
  required?: boolean;
  children: React.ReactNode;
  requiredLabel: string;
}) {
  return (
    <Card>
      <CardHead
        dense
        title={
          <span className="flex min-w-0 items-center gap-2.5">
            <span
              aria-hidden
              className="num inline-flex size-6 shrink-0 items-center justify-center rounded-pill bg-sunken text-meta font-semibold text-ink-2"
            >
              {n}
            </span>
            {/* The number is decorative; the heading carries the name. */}
            <span className="min-w-0 truncate">
              <span className="sr-only">{`${n}. `}</span>
              {title}
            </span>
          </span>
        }
        trailing={required ? <Tag tone="warn">{requiredLabel}</Tag> : undefined}
      />
      <CardBody className="px-5 py-4">{children}</CardBody>
    </Card>
  );
}

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function OnboardTenantPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  /* The endpoints behind this screen each call `require('tenant.manage')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("tenant.manage"))) {
    return <NotPermitted capability="tenant.manage" locale={locale} t={t} />;
  }

  const ar = locale === "ar";
  const req = t("onboarding.required");
  const templates = (await listReportTemplates()).filter((x) => x.status === "published");

  const idx = (key: (typeof SECTIONS)[number]) => SECTIONS.indexOf(key) + 1;

  return (
    <div className="flex flex-col gap-5">
      <nav className="flex items-center gap-1.5 text-body text-ink-3">
        <Link href={`/${locale}/console/admin`} className="hover:text-ink hover:underline">
          {t("admin.tenantsTitle")}
        </Link>
        <Chevron size={11} />
        <span className="text-ink-2">{t("onboarding.title")}</span>
      </nav>

      <SectionHead
        title={t("onboarding.title")}
        caption={t("onboarding.subtitle")}
        trailing={
          <div className="flex flex-wrap gap-2">
            <Button size="sm">{t("common.save")}</Button>
            <Button variant="primary" size="sm">
              {t("onboarding.activate")}
            </Button>
          </div>
        }
      />

      {/* A contents strip. Nine sections is more than fits on one screen,
          and anchors cost nothing and need no JavaScript. */}
      <Card tone="flush">
        <CardBody className="px-4 py-3">
          <ol className="flex flex-wrap gap-x-4 gap-y-1.5">
            {SECTIONS.map((key, i) => (
              <li key={key} className="flex items-center gap-1.5">
                <span aria-hidden className="num text-meta font-semibold text-muted">
                  {i + 1}
                </span>
                <a
                  href={`#s-${key}`}
                  className="t-fast text-body text-ink-2 hover:text-accent-text hover:underline"
                >
                  {t(`onboarding.steps.${key}`)}
                </a>
              </li>
            ))}
          </ol>
        </CardBody>
      </Card>

      {/* ── 1. Identity and package ───────────────────────────────────── */}
      <div id={`s-${SECTIONS[0]}`} className="scroll-mt-20">
        <Section
          n={idx("identity")}
          title={t("onboarding.steps.identity")}
          required
          requiredLabel={req}
        >
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("onboarding.tenantName")}</FieldLabel>
              <Input placeholder={ar ? "مثال: بنك المثال" : "e.g. Example Bank"} />
            </label>
            <label className="flex flex-col gap-1.5">
              {/* Both names are required, not just the Latin one: the portal,
                  the reports and the takedown correspondence all render in
                  whichever language the recipient reads. */}
              <FieldLabel>{t("onboarding.tenantNameAr")}</FieldLabel>
              <Input placeholder="بنك المثال" />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("onboarding.sector")}</FieldLabel>
              <Input placeholder={ar ? "الخدمات المصرفية" : "Retail banking"} />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("admin.package")}</FieldLabel>
              <Select
                value="pro"
                options={[
                  { value: "basic", label: t("admin.basic") },
                  { value: "pro", label: t("admin.pro") },
                  { value: "enterprise", label: t("admin.enterprise") },
                ]}
              />
            </label>
          </div>
          <Note tone="neutral">{t("onboarding.lifecycleNote")}</Note>
        </Section>
      </div>

      {/* ── 2. Contacts ───────────────────────────────────────────────── */}
      <div id={`s-${SECTIONS[1]}`} className="scroll-mt-20">
        <Section
          n={idx("contacts")}
          title={t("onboarding.steps.contacts")}
          required
          requiredLabel={req}
        >
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("onboarding.primaryContact")}</FieldLabel>
              <Input placeholder="name@tenant.example" />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("onboarding.securityContact")}</FieldLabel>
              <Input placeholder="soc@tenant.example" />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel hint={t("onboarding.escalationContactHint")}>
                {t("onboarding.escalationContact")}
              </FieldLabel>
              <Input placeholder="duty-manager@tenant.example" />
            </label>
          </div>
        </Section>
      </div>

      {/* ── 3. Assets ─────────────────────────────────────────────────── */}
      <div id={`s-${SECTIONS[2]}`} className="scroll-mt-20">
        <Section
          n={idx("assets")}
          title={t("onboarding.steps.assets")}
          required
          requiredLabel={req}
        >
          <div className="flex flex-col gap-4">
            <div className="flex flex-col gap-1.5">
              <FieldLabel hint={t("onboarding.brandTermsHint")}>
                {t("onboarding.brandTerms")}
              </FieldLabel>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <Input placeholder={ar ? "exbank (لاتيني)" : "exbank (Latin)"} />
                <Input placeholder="بنك المثال" />
              </div>
              <Button size="sm" variant="quiet" className="self-start">
                <IconPlus className="size-4" />
                {t("common.add")}
              </Button>
            </div>

            <div className="flex flex-col gap-1.5">
              <FieldLabel hint={t("onboarding.ownedDomainsHint")}>
                {t("onboarding.ownedDomains")}
              </FieldLabel>
              <Input placeholder="tenant.example, *.tenant.example, 51.12.0.0/24" mono />
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <label className="flex flex-col gap-1.5">
                <FieldLabel>{t("onboarding.socialHandles")}</FieldLabel>
                <Input placeholder="@exbank" mono />
              </label>
              <label className="flex flex-col gap-1.5">
                <FieldLabel>{t("onboarding.executives")}</FieldLabel>
                <Input placeholder={ar ? "الاسم، المنصب، المُعرِّف الرسمي" : "Name, role, official handle"} />
              </label>
            </div>
          </div>
        </Section>
      </div>

      {/* ── 4. Brand reference assets ────────────────────────────────── */}
      <div id={`s-${SECTIONS[3]}`} className="scroll-mt-20">
        <Section
          n={idx("brandAssets")}
          title={t("onboarding.steps.brandAssets")}
          required
          requiredLabel={req}
        >
          <div className="flex flex-col">
            <SettingRow label={t("onboarding.logoFiles")}>
              <Button size="sm">{t("common.add")}</Button>
            </SettingRow>
            <SettingRow
              label={
                <span className="flex items-center gap-1.5">
                  <IconLock className="size-3.5 shrink-0 text-med-ink" />
                  {t("onboarding.referenceScreens")}
                </span>
              }
              hint={t("onboarding.referenceScreensHint")}
            >
              <Button size="sm">{t("common.add")}</Button>
            </SettingRow>
            <SettingRow label={t("onboarding.brandColours")}>
              <Input value="#1c5fa8" mono className="w-[128px]" />
            </SettingRow>
          </div>
        </Section>
      </div>

      {/* ── 5. Cadence and quotas ───────────────────────────────────── */}
      <div id={`s-${SECTIONS[4]}`} className="scroll-mt-20">
        <Section n={idx("cadence")} title={t("onboarding.steps.cadence")} requiredLabel={req}>
          <div className="flex flex-col">
            <SettingRow label={t("admin.cadence")} hint={t("admin.cadenceSubtitle")}>
              <Select
                value="every_6h"
                className="w-[180px]"
                options={(["hourly", "every_6h", "every_12h", "daily", "weekly"] as const).map(
                  (c) => ({ value: c, label: t(`admin.${c}`) }),
                )}
              />
            </SettingRow>
            {(
              [
                ["domains", "25"],
                ["handles", "20"],
                ["takedowns", "50"],
              ] as const
            ).map(([key, value]) => (
              <SettingRow key={key} label={t(`admin.limits.${key}`)}>
                <div className="flex items-center gap-2">
                  <Input value={value} mono className="w-[96px]" />
                  <span className="text-meta text-ink-3">
                    {t("admin.packageLimit")}: <span className="num">{fmtNum(Number(value), locale)}</span>
                  </span>
                </div>
              </SettingRow>
            ))}
          </div>
          <Note tone="neutral">{t("operations.resolutionOrderHint")}</Note>
        </Section>
      </div>

      {/* ── 6. Brand-seed authorisation ─────────────────────────────── */}
      <div id={`s-${SECTIONS[5]}`} className="scroll-mt-20">
        <Section
          n={idx("authorisation")}
          title={t("onboarding.steps.authorisation")}
          required
          requiredLabel={req}
        >
          <div className="flex flex-col gap-4">
            <Note tone="warn">{t("onboarding.authorisationHint")}</Note>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <label className="flex flex-col gap-1.5">
                <FieldLabel>{t("onboarding.authorisingParty")}</FieldLabel>
                <Input placeholder={ar ? "المستشار العام" : "General Counsel"} />
              </label>
              <label className="flex flex-col gap-1.5">
                <FieldLabel>{t("onboarding.effectiveFrom")}</FieldLabel>
                <Input placeholder="2026-12-01" mono />
              </label>
              <label className="flex flex-col gap-1.5">
                <FieldLabel>{t("admin.expires")}</FieldLabel>
                <Input placeholder="2027-12-01" mono />
              </label>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <Button size="sm">{t("onboarding.authorisationUpload")}</Button>
              <span className="flex items-center gap-1.5 text-meta text-med-ink">
                <IconAlert className="size-3.5 shrink-0" />
                {t("admin.brandSeedHint")}
              </span>
            </div>
          </div>
        </Section>
      </div>

      {/* ── 7. Reporting and delivery ──────────────────────────────── */}
      <div id={`s-${SECTIONS[6]}`} className="scroll-mt-20">
        <Section n={idx("delivery")} title={t("onboarding.steps.delivery")} requiredLabel={req}>
          <div className="flex flex-col">
            <SettingRow label={t("reports.template")}>
              <Select
                value={templates[0]?.id}
                className="w-[260px]"
                options={templates.map((x) => ({
                  value: x.id,
                  label: `${ar ? x.nameAr : x.name} v${x.version}`,
                }))}
              />
            </SettingRow>
            <SettingRow label={t("reports.language")} hint={t("portal.correspondenceLanguageHint")}>
              <Select
                value="ar"
                className="w-[140px]"
                options={[
                  { value: "en", label: "English" },
                  { value: "ar", label: "العربية" },
                ]}
              />
            </SettingRow>
            <SettingRow label={t("templates.cc")} stacked>
              <Input placeholder="soc@tenant.example, ciso@tenant.example" mono />
            </SettingRow>
            <SettingRow label={t("templates.bcc")} stacked>
              <Input placeholder="archive@sentinel-mssp.example" mono />
            </SettingRow>
          </div>
        </Section>
      </div>

      {/* ── 8. Escalation policy ───────────────────────────────────── */}
      <div id={`s-${SECTIONS[7]}`} className="scroll-mt-20">
        <Section n={idx("escalation")} title={t("onboarding.steps.escalation")} requiredLabel={req}>
          <div className="flex flex-col">
            <SettingRow label={t("admin.holdTimer")}>
              <Select
                value="30"
                className="w-[128px]"
                options={[15, 30, 45, 60].map((m) => ({
                  value: String(m),
                  label: `${fmtNum(m, locale)} min`,
                }))}
              />
            </SettingRow>
            <SettingRow
              label={
                <span className="flex items-center gap-1.5">
                  <IconLock className="size-3.5 shrink-0 text-med-ink" />
                  {t("admin.timeoutPolicy")}
                </span>
              }
              hint={t("admin.timeoutWarning")}
            >
              <Select
                value="hold_indefinitely"
                className="w-[260px]"
                options={[
                  { value: "hold_indefinitely", label: t("admin.holdIndefinitely") },
                  { value: "auto_proceed", label: t("admin.autoProceed") },
                ]}
              />
            </SettingRow>
            <SettingRow label={t("admin.fourEyes")} hint={t("users.fourEyesNote")}>
              <Toggle on label={t("admin.fourEyes")} />
            </SettingRow>
          </div>
        </Section>
      </div>

      {/* ── 9. Review and activate ─────────────────────────────────── */}
      <div id={`s-${SECTIONS[8]}`} className="scroll-mt-20">
        <Section n={idx("review")} title={t("onboarding.steps.review")} requiredLabel={req}>
          <div className="flex flex-col gap-4">
            <ul className="flex flex-col gap-2">
              {(
                [
                  "identity",
                  "contacts",
                  "assets",
                  "brandAssets",
                  "authorisation",
                ] as const
              ).map((key) => (
                <li key={key} className="flex items-center gap-2.5">
                  {/* Nothing has been filled in, so every check is neutral.
                      A green tick on an empty form is a lie about state. */}
                  <IconCheck className="size-4 shrink-0 text-border-strong" />
                  <span className="min-w-0 flex-1 text-body text-ink-2">
                    {t(`onboarding.steps.${key}`)}
                  </span>
                  <Tag tone="warn">{req}</Tag>
                </li>
              ))}
            </ul>

            <Note tone="accent">{t("onboarding.activateHint")}</Note>

            <div className={cn("flex flex-wrap gap-2 border-t border-border-subtle pt-4")}>
              <Button variant="primary" size="lg">
                {t("onboarding.activate")}
              </Button>
              <Button size="lg">{t("common.save")}</Button>
            </div>
          </div>
        </Section>
      </div>

      <Note tone="neutral">{t("common.unsavedHint")}</Note>
    </div>
  );
}
