import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, currentUser, platformSettings } from "@/lib/data";
import { listMailboxes } from "@/lib/data";
import { fmtDate, fmtNum, lri } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  CodeBlock,
  DateText,
  Note,
  Num,
  SectionHead,
  Select,
  SettingRow,
  StatusPill,
  Tag,
  Toggle,
} from "@/components/ui/primitives";
import { IconLock, IconMail } from "@/components/chrome/icons";

/* Platform settings.
 *
 * The purpose of this screen is to make one claim checkable: these are
 * configuration values, not code constants. Every row is therefore a
 * control with its current value, not a paragraph describing a behaviour —
 * including the ones nobody will ever change, because "it is configurable"
 * and "you may change it" are different statements and only the first is
 * being made here.
 *
 * Two sections carry more prose than the rest, and deliberately:
 *
 *   · Secrets management is a documented deviation from the statement of
 *     work. The compensating controls are what make it acceptable, so they
 *     are stated on the screen a GRC reviewer will be shown, rather than
 *     living only in a document.
 *   · Deliverability is not cosmetic for this product. A takedown request
 *     that lands in a provider's spam folder is a takedown that does not
 *     happen, so SPF, DKIM and DMARC get their own row with a pass state.
 *
 * Scope note: this is a super_admin screen. An operator_admin configures
 * tenants, not the platform — stated in a note rather than enforced by
 * hiding, because hiding a control is never the authorisation control
 * (FR-RBAC-02). */

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function PlatformSettingsPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  /* The endpoints behind this screen each call `require('operations.view')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("operations.view"))) {
    return <NotPermitted capability="operations.view" locale={locale} t={t} />;
  }

  const mailboxes = await listMailboxes();

  const s = await platformSettings();
  const user = await currentUser();
  const ar = locale === "ar";

  /* The signed-in demo user is an approver, not a super_admin. Rather than
     pretend otherwise, the screen says whose screen this is. */
  const isSuperAdmin = user.role === "super_admin";

  const dmarcTone = s.mail.dmarc === "pass" ? "ok" : s.mail.dmarc === "none" ? "warn" : "bad";

  return (
    <div className="flex flex-col gap-5">
      <SectionHead
        title={t("settings.title")}
        caption={t("settings.subtitle")}
        trailing={
          <Button variant="primary" size="sm" disabled={!isSuperAdmin}>
            {t("common.save")}
          </Button>
        }
      />

      {!isSuperAdmin ? <Note tone="warn">{t("settings.superAdminOnly")}</Note> : null}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* ── Session and sign-in ─────────────────────────────────────── */}
        <Card>
          <CardHead title={t("settings.sessionPolicy")} dense />
          <CardBody className="px-5 py-1">
            <SettingRow label={t("settings.absoluteLifetime")}>
              <Select
                value={String(s.session.absoluteHours)}
                className="w-[112px]"
                options={[4, 8, 12].map((h) => ({
                  value: String(h),
                  label: `${fmtNum(h, locale)} h`,
                }))}
              />
            </SettingRow>
            <SettingRow label={t("settings.idleTimeout")}>
              <Select
                value={String(s.session.idleMinutes)}
                className="w-[112px]"
                options={[15, 30, 60].map((m) => ({
                  value: String(m),
                  label: `${fmtNum(m, locale)} min`,
                }))}
              />
            </SettingRow>
            <SettingRow
              label={t("settings.invalidateOnRoleChange")}
              hint={t("settings.invalidateHint")}
            >
              <Toggle
                on={s.session.invalidateOnRoleChange}
                label={t("settings.invalidateOnRoleChange")}
              />
            </SettingRow>
          </CardBody>
        </Card>

        {/* ── MFA ─────────────────────────────────────────────────────── */}
        <Card>
          <CardHead
            title={t("settings.mfaPolicy")}
            trailing={<StatusPill tone="ok" label={t("common.required")} />}
            dense
          />
          <CardBody className="px-5 py-1">
            <SettingRow label={t("settings.mfaOperator")}>
              {/* Mandatory and not switchable. A toggle here would imply the
                  platform will run without it. */}
              <span className="flex items-center gap-1.5 text-meta font-medium text-ok-ink">
                <IconLock className="size-3.5" />
                {t("common.required")}
              </span>
            </SettingRow>
            <SettingRow label={t("settings.mfaTenant")} hint={t("settings.mfaTenantHint")}>
              <Toggle on={s.mfa.tenantRequired} label={t("settings.mfaTenant")} />
            </SettingRow>
            <SettingRow label={t("settings.mfaMethods")} stacked>
              <div className="flex flex-wrap gap-1.5">
                {s.mfa.methods.map((m) => (
                  <Tag key={m} tone="accent">
                    {t(`users.mfaMethods.${m}`)}
                  </Tag>
                ))}
              </div>
            </SettingRow>
          </CardBody>
        </Card>
      </div>

      {/* ── Retention and erasure ─────────────────────────────────────── */}
      <Card>
        <CardHead title={t("settings.retention")} dense />
        <CardBody className="px-5 py-1">
          <SettingRow label={t("settings.retentionPeriod")} hint={t("settings.retentionHint")}>
            <Select
              value={String(s.retention.years)}
              className="w-[148px]"
              options={[3, 5, 7, 10].map((y) => ({
                value: String(y),
                label: `${fmtNum(y, locale)} ${ar ? "سنوات" : "years"}`,
              }))}
            />
          </SettingRow>
          <SettingRow label={t("settings.archiveThenPurge")}>
            <Toggle on={s.retention.archiveThenPurge} label={t("settings.archiveThenPurge")} />
          </SettingRow>
          <SettingRow
            label={t("settings.cryptoShredding")}
            hint={t("settings.cryptoShreddingHint")}
          >
            <Toggle on={s.retention.cryptoShredding} label={t("settings.cryptoShredding")} />
          </SettingRow>
          <SettingRow label={t("settings.defaultLocale")} hint={t("profile.timezoneHint")}>
            <div className="flex flex-wrap items-center gap-2">
              <Select
                value={s.locale.defaultLocale}
                className="w-[128px]"
                options={[
                  { value: "en", label: "English" },
                  { value: "ar", label: "العربية" },
                ]}
              />
              <Select
                value={s.locale.timezone}
                className="w-[168px]"
                options={[
                  { value: "Asia/Riyadh", label: "Asia/Riyadh (UTC+3)" },
                  { value: "UTC", label: "UTC" },
                ]}
              />
            </div>
          </SettingRow>
        </CardBody>
      </Card>

      {/* ── Mail delivery ─────────────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("settings.mailDelivery")}
          dense
          trailing={<StatusPill tone="ok" label={t("health.available")} />}
        />
        <CardBody className="px-5 py-1">
          <SettingRow label={t("settings.transport")} hint={t("settings.transportHint")}>
            <Select
              value={s.mail.transport}
              className="w-[180px]"
              options={[
                { value: "microsoft_graph", label: t("settings.microsoft_graph") },
                { value: "smtp", label: t("settings.smtp") },
              ]}
            />
          </SettingRow>
          <SettingRow
            label={t("settings.accessPolicy")}
            hint={ar ? s.mail.accessPolicyAr : s.mail.accessPolicy}
            stacked
          >
            <ul className="flex flex-wrap gap-x-5 gap-y-1.5">
              {mailboxes.map((m) => (
                <li key={m.id} className="flex items-center gap-1.5">
                  <IconMail className="size-3.5 shrink-0 text-ink-3" />
                  <span className="ident text-meta text-ink-2">{m.address}</span>
                </li>
              ))}
            </ul>
          </SettingRow>
          <SettingRow
            label={t("settings.deliverability")}
            hint={t("settings.deliverabilityHint")}
            stacked
          >
            <div className="flex w-full min-w-0 flex-col gap-2.5">
              <div className="flex flex-wrap gap-x-6 gap-y-2">
                {(["spf", "dkim"] as const).map((k) => (
                  <StatusPill
                    key={k}
                    tone={s.mail[k] === "pass" ? "ok" : "bad"}
                    label={`${k.toUpperCase()} ${t(`settings.${s.mail[k]}`)}`}
                  />
                ))}
                <StatusPill
                  tone={dmarcTone}
                  label={`DMARC ${s.mail.dmarc === "none" ? t("common.none") : t(`settings.${s.mail.dmarc}`)}`}
                />
              </div>
              <CodeBlock label={t("settings.dmarcPolicy")}>{s.mail.policy}</CodeBlock>
            </div>
          </SettingRow>
        </CardBody>
      </Card>

      {/* ── Secrets ───────────────────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("settings.secrets")}
          dense
          trailing={
            <Button size="sm" disabled={!isSuperAdmin} title={lri(t("settings.rotateHint"))}>
              {t("settings.rotateMasterKey")}
            </Button>
          }
        />
        <CardBody className="flex flex-col gap-3 px-5 py-4">
          <Note tone="warn">{t("settings.secretsDeviation")}</Note>
          {/* Not a <dl>: SettingRow emits spans, and a description list
              whose children are not dt/dd pairs is invalid markup that a
              screen reader announces as an empty list. */}
          <div className="flex flex-col">
            <SettingRow label={t("settings.masterKey")}>
              <span className="max-w-[46ch] text-end text-body text-ink-2">
                {ar ? s.secrets.masterKeySourceAr : s.secrets.masterKeySource}
              </span>
            </SettingRow>
            <SettingRow label={t("settings.lastRotated")}>
              <DateText className="text-ui text-ink-2">
                {fmtDate(s.secrets.lastRotatedAt, locale)}
              </DateText>
            </SettingRow>
            <SettingRow label={t("settings.rotationDue")}>
              <DateText className="text-ui text-ink-2">
                {fmtDate(s.secrets.rotationDueAt, locale)}
              </DateText>
            </SettingRow>
            <SettingRow label={t("settings.wrappedKeys")} hint={t("settings.wrappedKeysHint")}>
              <Num className="text-ui font-medium text-ink">
                {fmtNum(s.secrets.wrappedKeys, locale)}
              </Num>
            </SettingRow>
          </div>
          <p className="text-body leading-relaxed text-ink-3">{t("settings.rotateHint")}</p>
        </CardBody>
      </Card>

      {/* ── Capture sandbox ──────────────────────────────────────────── */}
      <Card>
        <CardHead title={t("settings.captureSandbox")} caption={t("settings.captureHint")} dense />
        <CardBody className="px-5 py-1">
          <SettingRow label={t("settings.sandboxed")}>
            <StatusPill tone="ok" label={t("common.enabled")} />
          </SettingRow>
          <SettingRow label={t("settings.readOnlyRoot")}>
            <StatusPill
              tone={s.capture.readOnlyRoot ? "ok" : "bad"}
              label={s.capture.readOnlyRoot ? t("common.enabled") : t("common.disabled")}
            />
          </SettingRow>
          <SettingRow label={t("settings.egress")}>
            <Tag tone="ok">{t("settings.restricted")}</Tag>
          </SettingRow>
          <SettingRow label={t("settings.concurrency")}>
            <Select
              value={String(s.capture.concurrency)}
              className="w-[96px]"
              options={[1, 2, 4, 8].map((n) => ({
                value: String(n),
                label: fmtNum(n, locale),
              }))}
            />
          </SettingRow>
        </CardBody>
      </Card>

      <Note tone="accent">{t("settings.auditNote")}</Note>
      <Note tone="neutral">{t("common.unsavedHint")}</Note>
    </div>
  );
}
